from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from scilore.api.app import create_app


def test_parallel_reads_are_consistent(lib):
    """All routes share one SQLite connection, so each must take the lock (/meta once did not)."""
    for i in range(20):
        lib.create("idea", f"Idea {i}")
        lib.create("venue", f"Venue {i}", data={"deadline": "2999-01-01"})
    client = TestClient(create_app(lib), raise_server_exceptions=False)
    paths = ["/api/meta", "/api/upcoming?days=60", "/api/entities?type=idea", "/api/export/bibtex"]
    expected = {p: client.get(p).text for p in paths}

    def fetch(path):
        r = client.get(path)
        return path, r.status_code, r.text

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(fetch, paths * 100))
    assert [(p, code) for p, code, text in results if code != 200 or text != expected[p]] == []
