from elasticsearch import Elasticsearch

ES_URL = "http://localhost:9200"

_es = None


def get_client() -> Elasticsearch:
    global _es
    if _es is None:
        _es = Elasticsearch(ES_URL, request_timeout=60, retry_on_timeout=True, max_retries=3)
    return _es
