from bandaid.instruments import available_instruments, load_instrument


def test_fork_with_origin_profile_is_installed():
    # Upstream bandaid has no Origin profile; finding it proves the fork is in use.
    assert "Origin" in available_instruments()
    assert load_instrument("Origin").obs_time_zone == "local"
