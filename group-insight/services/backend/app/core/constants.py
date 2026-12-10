APP_VERSION = "0.1.0"
STATS_ALGO = "stats-v1"
GRAPH_ALGO = "graph-v1"
TOKENIZER_VERSION = "jieba-v1"
REPORT_TEMPLATE = "report-v1"
SCHEMA_VERSION = "1"

MESSAGE_TYPES = frozenset(
    {"text", "image", "voice", "video", "sticker", "file", "link", "system", "unknown"}
)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

# Locked against WeFlow HTTP API doc (localhost, Bearer token, ChatLab pull).
WEFLOW_CONTRACT_VERSION = "weflow-http-api-v1"
WEFLOW_CONTRACT_LOCKED = True

DEFAULT_SETTINGS = {
    "timezone": "Asia/Shanghai",
    "retention_days": "",
    "extra_stopwords": "",
    "user_dict": "",
    "filter_noise": "1",
    "min_token_len": "2",
    "segment_gap_minutes": "15",
    "silence_gap_minutes": "30",
    "quiet_start": "",
    "quiet_end": "",
    "graph_resolution": "1.0",
    "graph_seed": "42",
    "weight_reply": "1",
    "weight_mention": "1",
}
