"""Generate exact fixed-point matrix expressions consumed by the SSP IRAM evaluator."""


class Program:
    def __init__(self, name):
        self.lines = ["org " + name[1:] if name.startswith("$") else name + ":"]
        self.next = 0x90

    def op(self, op, a=2, b=2, d=None):
        if d is None:
            d = self.next
            self.next += 1
        assert self.next < 0xE0
        self.lines += [
            f"    dw @op_{op}",
            f"    dw {d:04x}",
            f"    dw {a:04x}",
            f"    dw {b:04x}",
        ]
        return d

    def mov(self, a, d):
        return self.op("move", a, d=d)

    def neg(self, a):
        return self.op("neg", a)

    def q(self, a, b):
        return self.op("multiply", a, b)

    def add(self, a, b):
        return self.op("add", a, b)

    def dot2(self, a, b, c, d, negative_first=False):
        # Pack pairs before accumulation; products must not truncate separately.
        x = self.next
        self.mov(a, x)
        self.mov(c, x + 1)
        self.mov(b, x + 2)
        self.mov(d, x + 3)
        self.next += 4
        return self.op("dot2_negative_first" if negative_first else "dot2", x, x + 2)

    def end(self, handler):
        self.op(handler)


def source():
    out = []
    p = Program("common_program")
    for i, (angle, op) in enumerate(
        [
            (0x17, "cos"),
            (0x17, "sin"),
            (0x18, "cos"),
            (0x18, "sin"),
            (0x19, "cos"),
            (0x19, "sin"),
        ]
    ):
        p.op(op, angle, d=0x20 + i)
    p.end("choose")
    out += p.lines
    p = Program("flat_program")
    p.op("subtract", 0x13, 0x17, d=0x26)
    p.op("cos", 0x26, d=0x27)
    p.op("sin", 0x26, d=0x28)
    vals = [
        0x27,
        2,
        0x28,
        p.q(p.neg(0x23), 0x28),
        0x22,
        p.q(0x23, 0x27),
        p.q(p.neg(0x22), 0x28),
        p.neg(0x23),
        p.q(0x22, 0x27),
    ]
    for i, v in enumerate(vals):
        p.mov(v, 0x80 + i)
    p.end("tail")
    out += p.lines
    p = Program("general_program")
    for i, (angle, op) in enumerate(
        [
            (0x14, "cos"),
            (0x14, "sin"),
            (0x15, "cos"),
            (0x15, "sin"),
            (0x13, "cos"),
            (0x13, "sin"),
        ]
    ):
        p.op(op, angle, d=0x26 + i)
    cx, sx, cr, sr, cy, sy = range(0x26, 0x2C)
    xs = p.q(sx, sr)
    xc = p.q(sx, cr)
    vals = [
        p.add(p.q(cy, cr), p.q(sy, xs)),
        p.add(p.q(cy, p.neg(sr)), p.q(sy, xc)),
        p.q(sy, cx),
        p.q(cx, sr),
        p.q(cx, cr),
        p.neg(sx),
        p.add(p.q(p.neg(sy), cr), p.q(cy, xs)),
        p.add(p.q(p.neg(sy), p.neg(sr)), p.q(cy, xc)),
        p.q(cy, cx),
    ]
    for i, v in enumerate(vals):
        p.mov(v, 0x50 + i)
    # Reclaim expression scratch before view matrix and dot products.
    p.next = 0x90
    vals = [
        0x20,
        2,
        p.neg(0x21),
        p.q(0x23, 0x21),
        0x22,
        p.q(0x23, 0x20),
        p.q(0x22, 0x21),
        p.neg(0x23),
        p.q(0x22, 0x20),
    ]
    for i, v in enumerate(vals):
        p.mov(v, 0x60 + i)
    for row in range(3):
        for col in range(3):
            p.op("dot3", 0x60 + row * 3, 0x50 + col, d=0x80 + row * 3 + col)
    p.end("tail")
    out += p.lines
    p = Program("translation_program")
    vz = p.dot2(0x10, 0x21, 0x12, 0x20)
    p.mov(p.dot2(0x10, 0x20, 0x12, p.neg(0x21)), 0x89)
    p.mov(p.dot2(0x11, 0x22, vz, 0x23), 0x8A)
    p.mov(p.dot2(0x11, 0x23, vz, 0x22, negative_first=True), 0x8B)
    p.end("scale_choose")
    out += p.lines
    p = Program("scale_program")
    for i in range(9):
        p.op("scale", 0x80 + i, 0x16, d=0x80 + i)
    p.end("roll_choose")
    out += p.lines
    p = Program("roll_program")
    vals = []
    for x, y in [(0x80, 0x83), (0x81, 0x84), (0x82, 0x85), (0x89, 0x8A)]:
        # Each output is committed only after both original operands were used.
        p.next = 0x90
        a = p.dot2(0x24, x, 0x25, y)
        b = p.dot2(p.neg(0x25), x, 0x24, y)
        p.mov(a, x)
        p.mov(b, y)
    p.end("store")
    out += p.lines
    return "\n".join(out) + "\n"
