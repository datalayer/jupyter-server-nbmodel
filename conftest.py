import pytest

pytest_plugins = [
    "pytest_jupyter.jupyter_server",
    "jupyter_server.pytest_plugin",
    "jupyter_server_fileid.pytest_plugin",
    "jupyter_server_ydoc.pytest_plugin"
]


@pytest.fixture
def collaboration_backend(request):
    """The collaboration backend of the test server: Loro unless a test is
    parametrized with another (``indirect=True``)."""
    return getattr(request, "param", "loro")


@pytest.fixture
def jp_server_config(jp_root_dir, jp_server_config, collaboration_backend, tmp_path):
    config = {
        'ServerApp': {
            'jpserver_extensions': {
                # The Loro backend needs no jupyter-collaboration.
                'jupyter_server_ydoc': collaboration_backend == "yjs",
                'jupyter_server_fileid': True,
                'jupyter_server_nbmodel': True,
            },
            'token': '',
            'password': '',
            'disable_check_xsrf': True
        },
        "Extension": {
            "collaboration_backend": collaboration_backend,
            "loro_snapshot_dir": str(tmp_path / "loro-snapshots"),
        },
        "BaseFileIdManager": {
            "root_dir": str(jp_root_dir),
            "db_path": str(jp_root_dir.joinpath(".fid_test.db")),
            "db_journal_mode": "OFF",
        },
    }
    if collaboration_backend == "yjs":
        config["SQLiteYStore"] = {"db_path": str(jp_root_dir.joinpath(".rtc_test.db"))}
        config["YDocExtension"] = {"document_save_delay": 1}
    return config
