from appendix_a.core.api import ExtractConfig


def test_config_defaults():
    cfg = ExtractConfig()
    assert cfg.dpi > 0
