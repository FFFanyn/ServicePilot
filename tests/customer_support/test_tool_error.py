import httpx
import pymysql
import pytest
from pydantic import BaseModel, ValidationError

from customer_support.tool_error import classify_tool_error


@pytest.mark.parametrize(("error", "expected"), [
    (TimeoutError("secret"), "timeout"),
    (httpx.ReadTimeout("secret"), "timeout"),
    (ConnectionError("secret"), "unavailable"),
    (pymysql.err.OperationalError(2003, "secret"), "unavailable"),
    (pymysql.err.OperationalError(1045, "secret"), "internal_error"),
    (ValueError("secret"), "internal_error"),
])
def test_error_classification(error, expected):
    assert classify_tool_error(error) == expected


def test_pydantic_validation_error():
    class Input(BaseModel):
        number: int
    with pytest.raises(ValidationError) as error:
        Input(number="invalid")
    assert classify_tool_error(error.value) == "invalid_input"
