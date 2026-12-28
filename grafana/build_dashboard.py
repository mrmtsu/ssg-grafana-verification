#!/usr/bin/env python3
"""ダッシュボード「公開した記事はサイトに出ているか」のJSONを作る。

使い方: python3 grafana/build_dashboard.py > grafana/dashboard.json

出力には置き換え用の目印が入っている。取り込むときに自分の環境の値へ置き換える。
  __DS_CMS__      microCMSの記事一覧を読むInfinityデータソースのUID
  __DS_SITE__     サイトの /site-status.json を読むInfinityデータソースのUID
  __DS_GITHUB__   GitHubデータソースのUID
  __DS_PROM__     記録ルールの保存先(Prometheus互換)のUID
  __CMS_URL__     microCMSの記事一覧のURL
  __SITE_URL__    サイトの /site-status.json のURL
  __GH_OWNER__ / __GH_REPO__ / __GH_WORKFLOW__   ビルドするワークフロー
"""
import json

GREEN, AMBER, RED, GRAY = "#73BF69", "#FFB357", "#F2495C", "#8E8E8E"

# microCMSとサイトでちがう記事。3種類を数える:
# サイトにない / 改定日時がちがう / microCMSにないのにサイトに残っている
DIFF = (
    "(SELECT A.id FROM A LEFT JOIN B ON A.id = B.id "
    "WHERE B.id IS NULL OR A.revisedAt <> B.revisedAt "
    "UNION ALL SELECT B.id FROM B LEFT JOIN A ON A.id = B.id WHERE A.id IS NULL) AS t"
)
# そのうち「サイトにない」「古いまま」だけ(取り下げ以外)
DIFF_CMS_SIDE = (
    "(SELECT A.id FROM A LEFT JOIN B ON A.id = B.id "
    "WHERE B.id IS NULL OR A.revisedAt <> B.revisedAt) AS u"
)
JST = "DATE_FORMAT(DATE_ADD({}, INTERVAL 9 HOUR), '%m/%d %H:%i')"
PARSE = "STR_TO_DATE({}, '%Y-%m-%dT%H:%i:%s.%fZ')"

COLS = [
    {"selector": "id", "text": "id", "type": "string"},
    {"selector": "title", "text": "title", "type": "string"},
    {"selector": "revisedAt", "text": "revisedAt", "type": "string"},
]


def infinity(ref, ds, url, root, cols=COLS):
    return {
        "refId": ref, "hide": True,
        "datasource": {"type": "yesoreyeram-infinity-datasource", "uid": ds},
        "type": "json", "source": "url", "format": "table", "parser": "backend",
        "url": url, "url_options": {"method": "GET", "data": ""},
        "root_selector": root, "columns": cols,
    }


def cms():
    return infinity("A", "__DS_CMS__", "__CMS_URL__", "contents")


def site():
    return infinity("B", "__DS_SITE__", "__SITE_URL__", "articles")


def site_built():
    return infinity("M", "__DS_SITE__", "__SITE_URL__", "",
                    [{"selector": "builtAt", "text": "builtAt", "type": "string"}])


def prom(ref, expr, instant=True, hide=True, legend=None):
    q = {"refId": ref, "hide": hide,
         "datasource": {"type": "prometheus", "uid": "__DS_PROM__"},
         "expr": expr, "instant": instant, "range": not instant}
    if legend:
        q["legendFormat"] = legend
    return q


def github():
    return {"refId": "G", "hide": True,
            "datasource": {"type": "grafana-github-datasource", "uid": "__DS_GITHUB__"},
            "queryType": "Workflow_Runs", "owner": "__GH_OWNER__",
            "repository": "__GH_REPO__", "options": {"workflow": "__GH_WORKFLOW__"}}


def sql(expr, alerting=False):
    q = {"refId": "C", "type": "sql", "expression": expr,
         "datasource": {"type": "__expr__", "uid": "__expr__"}}
    if alerting:
        q["format"] = "alerting"
    return q


ONLY_C = [{"id": "filterFramesByRefID", "options": {"include": "C"}}]

# 直近6分のあいだ一度もそろっていない = 5分以上ちがったまま
STUCK = "min_over_time(ssg_diff_articles[6m])"
# 最後にそろっていた時刻(秒)。ここから先がちがっている時間
LAST_OK = "max_over_time(timestamp(ssg_diff_articles == 0)[7d:1m])"


def value_map(pairs):
    return [{"type": "value", "options": {
        str(k): {"index": i, "text": text, "color": color}
        for i, (k, text, color) in enumerate(pairs)}}]


def stat(pid, title, grid, targets, field, mappings, size, color_mode="value",
         description=None, time_from=None, unit=None, decimals=None, thresholds=None):
    defaults = {"mappings": mappings,
                "thresholds": {"mode": "absolute",
                               "steps": thresholds or [{"color": "text", "value": None}]}}
    if unit:
        defaults["unit"] = unit
    if decimals is not None:
        defaults["decimals"] = decimals
    p = {"id": pid, "type": "stat", "title": title, "gridPos": grid,
         "hideTimeOverride": True, "transparent": True,
         "fieldConfig": {"defaults": defaults, "overrides": []},
         "options": {"colorMode": color_mode, "graphMode": "none", "justifyMode": "center",
                     "textMode": "value", "wideLayout": True,
                     "reduceOptions": {"calcs": ["lastNotNull"], "fields": field},
                     "text": {"titleSize": 13, "valueSize": size}},
         "targets": targets,
         "transformations": ONLY_C if any(t["refId"] == "C" for t in targets) else []}
    if description:
        p["description"] = description
    if time_from:
        p["timeFrom"] = time_from
    return p


def grid(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


panels = []

# ---- 1段目: 結論 / 次にすること / 続いている時間 ----
panels.append(stat(
    1, "いまの状態", grid(0, 0, 7, 4),
    [cms(), site(), prom("P", STUCK), sql(
        "SELECT CASE\n"
        " WHEN (SELECT COUNT(*) FROM A) = 0 OR (SELECT COUNT(*) FROM B) = 0 THEN 3\n"
        f" WHEN (SELECT COUNT(*) FROM {DIFF}) = 0 THEN 0\n"
        " WHEN COALESCE((SELECT MAX(__value__) FROM P), 0) > 0 THEN 2\n"
        " ELSE 1 END AS state", alerting=True)],
    "/state/",
    value_map([(0, "そろっている", GREEN), (1, "反映待ち", AMBER),
               (2, "止まっている", RED), (3, "確かめられない", GRAY)]),
    40, color_mode="background",
    description="microCMSで公開中の記事と、サイトに出ている記事を見比べた結果。"
                "ちがいが5分以上続くと「止まっている」になる。"))

panels.append(stat(
    2, "次にすること", grid(7, 0, 12, 4),
    [cms(), site(), prom("P", STUCK), prom("S", LAST_OK), github(), sql(
        "SELECT CASE\n"
        " WHEN (SELECT COUNT(*) FROM A) = 0 OR (SELECT COUNT(*) FROM B) = 0 THEN 30\n"
        f" WHEN (SELECT COUNT(*) FROM {DIFF}) = 0 THEN 0\n"
        " WHEN COALESCE((SELECT MAX(__value__) FROM P), 0) = 0 THEN 10\n"
        " WHEN (SELECT status FROM G ORDER BY created_at DESC LIMIT 1) <> 'completed' THEN 20\n"
        " WHEN COALESCE((SELECT UNIX_TIMESTAMP(MAX(created_at)) FROM G), 0)"
        " < COALESCE((SELECT MAX(__value__) FROM S), 0)\n"
        f"  THEN CASE WHEN (SELECT COUNT(*) FROM {DIFF_CMS_SIDE}) = 0 THEN 24 ELSE 21 END\n"
        " WHEN (SELECT conclusion FROM G ORDER BY created_at DESC LIMIT 1) = 'failure' THEN 22\n"
        " ELSE 23 END AS next_step")],
    "/next_step/",
    value_map([
        (0, "することはありません", GREEN),
        (10, "ビルドが終わるのを待つ（普段は1分以内）", AMBER),
        (20, "ビルドが実行中。終わるまで待つ", AMBER),
        (21, "ビルドが始まっていない → Webhookの設定とトークンを確認", RED),
        (24, "取り下げた記事が残っている → 公開終了のWebhook通知を確認", RED),
        (22, "ビルドかデプロイが失敗している → 実行ログを開く", RED),
        (23, "ビルドは成功したのに内容がちがう → 記事を取得するコードとキャッシュを確認", RED),
        (30, "microCMSかサイトのデータを取得できない → 接続を確認", GRAY),
    ]),
    22, time_from="7d",
    description="ちがいが続いている時間と、そのあいだのビルドの記録から絞り込んだ行き先。"))

panels.append(stat(
    3, "ちがいが続いている時間", grid(19, 0, 5, 4),
    [prom("A", f"((time() - {LAST_OK}) / 60) * (ssg_diff_articles > bool 0)", hide=False)],
    "",
    value_map([(0, "0分", GREEN)]),
    40, unit="suffix:分", decimals=0,
    thresholds=[{"color": GREEN, "value": None}, {"color": AMBER, "value": 1},
                {"color": RED, "value": 5}],
    description="最後にそろっていた時刻からの経過。普段は1分以内に反映される。"))

# ---- 2段目: 公開から表示までの3か所 ----
panels.append(stat(
    4, "① microCMSの最終更新", grid(0, 4, 8, 3),
    [cms(), sql(
        f"SELECT {JST.format(PARSE.format('MAX(revisedAt)'))} AS at_text FROM A")],
    "/at_text/", [], 24))

panels.append(stat(
    5, "② 最後のビルド", grid(8, 4, 8, 3),
    [github(), sql(
        "SELECT CONCAT(CASE WHEN status <> 'completed' THEN '実行中'"
        " WHEN conclusion = 'success' THEN '成功'"
        " WHEN conclusion = 'failure' THEN '失敗' ELSE conclusion END,"
        f" '（', {JST.format('created_at')}, '）') AS build_text"
        " FROM G ORDER BY created_at DESC LIMIT 1")],
    "/build_text/",
    [{"type": "regex", "options": {"pattern": "^(成功.*)$", "result": {"index": 0, "text": "$1", "color": GREEN}}},
     {"type": "regex", "options": {"pattern": "^(失敗.*)$", "result": {"index": 1, "text": "$1", "color": RED}}},
     {"type": "regex", "options": {"pattern": "^(実行中.*)$", "result": {"index": 2, "text": "$1", "color": AMBER}}}],
    24, time_from="7d"))

panels.append(stat(
    6, "③ サイトが作られた時刻", grid(16, 4, 8, 3),
    [site_built(), sql(
        f"SELECT {JST.format(PARSE.format('MAX(builtAt)'))} AS at_text FROM M")],
    "/at_text/", [], 24))

# ---- 3段目: 明細 ----
panels.append({
    "id": 7, "type": "table", "title": "ちがっている記事", "gridPos": grid(0, 7, 12, 6),
    "hideTimeOverride": True, "transparent": True,
    "fieldConfig": {"defaults": {}, "overrides": [
        {"matcher": {"id": "byName", "options": "title"},
         "properties": [{"id": "custom.width", "value": 260}]}]},
    "options": {"showHeader": True, "footer": {"show": False}},
    "targets": [cms(), site(), sql(
        "SELECT title, kind, microcms_at, site_at FROM (\n"
        " SELECT COALESCE(A.title, B.title) AS title,\n"
        "  CASE WHEN B.id IS NULL THEN 'サイトにない' ELSE '古いまま' END AS kind,\n"
        f"  {JST.format(PARSE.format('A.revisedAt'))} AS microcms_at,\n"
        f"  CASE WHEN B.id IS NULL THEN '—' ELSE {JST.format(PARSE.format('B.revisedAt'))} END AS site_at\n"
        " FROM A LEFT JOIN B ON A.id = B.id WHERE B.id IS NULL OR A.revisedAt <> B.revisedAt\n"
        " UNION ALL\n"
        f" SELECT B.title, 'サイトに残っている', '—', {JST.format(PARSE.format('B.revisedAt'))}\n"
        " FROM B LEFT JOIN A ON A.id = B.id WHERE A.id IS NULL\n"
        " UNION ALL\n"
        f" SELECT 'ありません', '', '', '' WHERE (SELECT COUNT(*) FROM {DIFF}) = 0\n"
        ") AS r")],
    "transformations": ONLY_C + [{"id": "organize", "options": {"renameByName": {
        "title": "記事", "kind": "どうちがうか", "microcms_at": "microCMS", "site_at": "サイト"}}}],
})

panels.append({
    "id": 8, "type": "table", "title": "最近のビルド", "gridPos": grid(12, 7, 12, 6),
    "hideTimeOverride": True, "transparent": True, "timeFrom": "7d",
    "fieldConfig": {"defaults": {}, "overrides": [
        {"matcher": {"id": "byName", "options": "created_at"},
         "properties": [{"id": "unit", "value": "time:MM/DD HH:mm"}]},
        {"matcher": {"id": "byName", "options": "conclusion"}, "properties": [
            {"id": "mappings", "value": [{"type": "value", "options": {
                "success": {"index": 0, "text": "成功", "color": GREEN},
                "failure": {"index": 1, "text": "失敗", "color": RED}}}]},
            {"id": "custom.cellOptions", "value": {"type": "color-text"}}]},
        {"matcher": {"id": "byName", "options": "event"}, "properties": [
            {"id": "mappings", "value": [{"type": "value", "options": {
                "repository_dispatch": {"index": 0, "text": "記事の公開"},
                "push": {"index": 1, "text": "コードの変更"},
                "workflow_dispatch": {"index": 2, "text": "手動"},
                "schedule": {"index": 3, "text": "定期実行"}}}]}]},
        {"matcher": {"id": "byName", "options": "html_url"}, "properties": [
            {"id": "mappings", "value": [{"type": "regex", "options": {
                "pattern": ".*", "result": {"index": 0, "text": "開く"}}}]},
            {"id": "links", "value": [{"title": "開く", "url": "${__value.raw}", "targetBlank": True}]}]}]},
    "options": {"showHeader": True, "footer": {"show": False}},
    "targets": [dict(github(), hide=False)],
    "transformations": [
        {"id": "sortBy", "options": {"fields": {}, "sort": [{"field": "created_at", "desc": True}]}},
        {"id": "limit", "options": {"limitField": 5}},
        {"id": "organize", "options": {
            "excludeByName": {k: True for k in [
                "head_branch", "head_sha", "id", "name", "run_number", "run_started_at",
                "status", "updated_at", "url", "workflow_id"]},
            "indexByName": {"created_at": 0, "conclusion": 1, "event": 2, "html_url": 3},
            "renameByName": {"created_at": "時刻", "conclusion": "結果",
                             "event": "きっかけ", "html_url": "ログ"}}}],
})

# ---- 4段目: 履歴 ----
panels.append({
    "id": 9, "type": "state-timeline", "gridPos": grid(0, 13, 24, 3), "transparent": True,
    "title": "履歴（緑: そろっている　黄: 反映待ち　赤: 止まっている）",
    "fieldConfig": {"defaults": {
        "custom": {"fillOpacity": 85, "lineWidth": 0},
        "mappings": value_map([(0, "そろっている", GREEN), (1, "反映待ち", AMBER),
                               (2, "止まっている", RED)]),
        "thresholds": {"mode": "absolute", "steps": [
            {"color": GREEN, "value": None}, {"color": AMBER, "value": 1},
            {"color": RED, "value": 2}]}}, "overrides": []},
    "options": {"alignValue": "left", "mergeValues": True, "rowHeight": 0.9,
                "showValue": "never", "legend": {"showLegend": False},
                "tooltip": {"mode": "single", "sort": "none"}},
    "targets": [prom("A", f"(ssg_diff_articles > bool 0) + ({STUCK} > bool 0)",
                     instant=False, hide=False, legend="状態")],
})

dashboard = {
    "uid": "ssg-reflection-v3",
    "title": "公開した記事はサイトに出ているか",
    "schemaVersion": 39, "editable": True, "timezone": "Asia/Tokyo",
    "refresh": "30s", "time": {"from": "now-3h", "to": "now"},
    "panels": panels,
}

print(json.dumps(dashboard, ensure_ascii=False, indent=2))
