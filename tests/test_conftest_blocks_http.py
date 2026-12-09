"""Spec 043 (FR-010): the shared guard blocks real HTTP in unit tests."""

import socket

import pytest
import requests


def test_requests_get_is_blocked():
    with pytest.raises(RuntimeError, match="busca-cv-lattes-api.cnpq.br"):
        requests.get("https://busca-cv-lattes-api.cnpq.br/", timeout=1)


def test_session_get_is_blocked():
    with pytest.raises(RuntimeError, match="blocked"):
        requests.Session().get("https://lattes.cnpq.br/0000000000000001", timeout=1)


def test_raw_socket_to_a_remote_host_is_blocked():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="blocked"):
            sock.connect(("203.0.113.10", 443))
    finally:
        sock.close()
