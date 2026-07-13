from pipefysdk import PipefySDK


def test_close_shuts_down_http_client():
    sdk = PipefySDK(token="x", url="http://example.com")
    assert sdk.http_client._client.is_closed is False
    sdk.close()
    assert sdk.http_client._client.is_closed is True


def test_context_manager_closes_on_exit():
    with PipefySDK(token="x", url="http://example.com") as sdk:
        assert sdk.http_client._client.is_closed is False
    assert sdk.http_client._client.is_closed is True
