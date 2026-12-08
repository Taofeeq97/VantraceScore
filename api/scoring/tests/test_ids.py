from common.ids import uuid7


def test_uuid7_sets_the_rfc_version():
    value = uuid7()
    assert value.version == 7
    assert value.variant == "specified in RFC 4122"
