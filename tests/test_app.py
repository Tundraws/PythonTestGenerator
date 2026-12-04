import pytest
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_page_loads_with_an_editable_function():
    page = client.get("/")
    script = client.get("/static/main.js")

    assert page.status_code == script.status_code == 200
    assert 'id="custom-source"' in page.text
    assert 'required>def example(x):' in page.text
    assert 'indent-help' not in page.text
    assert 'id="example"' not in page.text
    assert client.get("/api/examples").status_code == 404


@pytest.mark.parametrize("changes", [{"mode": "missing"}, {"seed": 3.5}])
def test_invalid_requests(changes):
    request = {
        "source": "def value(x):\n    return x",
        "minimum": 0, "maximum": 3, "mode": "fuzz",
    }
    request.update(changes)
    response = client.post("/api/runs", json=request)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
