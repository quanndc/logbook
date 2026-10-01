"""Create Elasticsearch index templates for insider-threat and system-health data.

Uses dynamic templates so we don't need to hardcode every CERT CSV column up front:
- any field ending in "date"/"time" -> date
- any other string field -> keyword (exact match, good for user/pc/activity filters)
  with a ".text" multi-field for full-text search (needed for url/content/subject fields).
"""
from elasticsearch import Elasticsearch

ES_URL = "http://localhost:9200"

INDEX_TEMPLATE = {
    "index_patterns": ["insider-*", "infra-*"],
    "template": {
        "settings": {"number_of_shards": 1, "number_of_replicas": 0},
        "mappings": {
            "dynamic_templates": [
                {
                    "dates": {
                        "match": "date",
                        "mapping": {"type": "date", "format": "M/d/yyyy H:mm:ss||MM/dd/yyyy HH:mm:ss||yyyy-MM-dd'T'HH:mm:ss||epoch_millis"}
                    }
                },
                {
                    "strings_as_keyword": {
                        "match_mapping_type": "string",
                        "mapping": {
                            "type": "keyword",
                            "fields": {"text": {"type": "text"}}
                        }
                    }
                }
            ]
        }
    }
}


def main():
    es = Elasticsearch(ES_URL)
    es.indices.put_index_template(name="logbook-template", body=INDEX_TEMPLATE)
    print("Index template 'logbook-template' created for patterns insider-*, infra-*")


if __name__ == "__main__":
    main()
