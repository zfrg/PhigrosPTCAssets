"""catalog.py:Addressables catalog 桶数据读取。"""
from phigros.catalog import ByteReader


def test_byte_reader_little_endian():
    # 读取器每次前进 4 字节,但只取前 3 字节按小端拼接(与上游 resource.ByteReader 一致)
    reader = ByteReader(bytes([0x00, 0x01, 0x02, 0xFF, 0x04, 0x05, 0x06, 0xFF]))
    assert reader.read_int() == 0x020100
    assert reader.position == 4
    assert reader.read_int() == 0x060504
    assert reader.position == 8


def test_byte_reader_matches_reference_behaviour():
    # 与上游 resource.ByteReader 的异或写法等价
    data = bytes([0x2A, 0x00, 0x00, 0x00])
    reader = ByteReader(data)
    assert reader.read_int() == data[0] ^ (data[1] << 8) ^ (data[2] << 16)


def test_byte_reader_advances_four_bytes():
    data = bytes([0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00])
    reader = ByteReader(data)
    assert [reader.read_int(), reader.read_int()] == [1, 2]


def test_byte_reader_out_of_range_raises():
    reader = ByteReader(bytes([0x01]))
    try:
        reader.read_int()
    except IndexError:
        return
    raise AssertionError("短数据应抛 IndexError")
