import struct

from .contracts import Packet, Ticket, integer

_CELL = struct.Struct('<i')
MAX_SLOTS = 8192
MAX_WIDTH = 128


def _raw(value, slots, width):
    if not isinstance(value, str) or len(value) != slots * width * _CELL.size * 2:
        raise ValueError('encoded tensor length disagrees with slots and width')
    try:
        return bytes.fromhex(value)
    except ValueError as exc:
        raise ValueError('gradient bytes must be hexadecimal') from exc


def _bitmap(value, slots):
    size = (slots + 7) // 8
    if not isinstance(value, str) or len(value) != size * 2:
        raise ValueError('validity bitmap length disagrees with slots')
    try:
        bitmap = bytes.fromhex(value)
    except ValueError as exc:
        raise ValueError('validity bitmap must be hexadecimal') from exc
    if slots % 8 and bitmap[-1] >> (slots % 8):
        raise ValueError('unused bits in the last bitmap byte must be zero')
    return bitmap


def unpack(frame, width):
    if not isinstance(frame, dict):
        raise ValueError('packet must be an object')
    ticket = Ticket.read(frame)
    ordinal = integer(frame.get('ordinal'), 'ordinal', 0, 100_000)
    slots = integer(frame.get('slots'), 'slots', 0, MAX_SLOTS)
    width = integer(width, 'width', 1, MAX_WIDTH)
    mask = _bitmap(frame.get('valid'), slots)
    raw = _raw(frame.get('words'), slots, width)
    layout = struct.Struct(f'<{width}i')
    rows = []
    for slot in range(slots):
        if mask[slot // 8] & (1 << (slot % 8)):
            rows.append(layout.unpack_from(raw, slot * layout.size))
    return Packet(ticket, ordinal, tuple(rows), width, slots)


def pack(ticket, ordinal, rows, width):
    width = integer(width, 'width', 1, MAX_WIDTH)
    integer(ordinal, 'ordinal', 0, 100_000)
    rows = list(rows)
    integer(len(rows), 'slots', 0, MAX_SLOTS)
    layout = struct.Struct(f'<{width}i')
    mask = bytearray((len(rows) + 7) // 8)
    tensor = bytearray(len(rows) * layout.size)
    for index, row in enumerate(rows):
        if row is None:
            continue
        if len(row) != width:
            raise ValueError('row has the wrong gradient width')
        for value in row:
            integer(value, 'gradient word', -(2**31), 2**31 - 1)
        mask[index // 8] |= 1 << (index % 8)
        layout.pack_into(tensor, index * layout.size, *row)
    return {
        'worker': ticket.worker, 'revision': ticket.revision, 'scale': ticket.scale,
        'ordinal': ordinal, 'slots': len(rows), 'valid': mask.hex(), 'words': tensor.hex(),
    }
