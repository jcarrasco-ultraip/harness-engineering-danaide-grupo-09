"""Assertions for the ticket listing HTTP contract."""


def assert_invalid_query_shape(response, invalid_fields, submitted_values) -> None:
    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"detail"}
    assert len(body["detail"]) == len(invalid_fields)
    assert {tuple(error["loc"]) for error in body["detail"]} == {
        ("query", field) for field in invalid_fields
    }
    assert all(set(error) == {"type", "loc", "msg"} for error in body["detail"])
    assert all(value not in response.text for value in submitted_values)
