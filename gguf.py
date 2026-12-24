"""Legge da un GGUF solo l'intestazione, anche a distanza: dice com'e' fatto senza scaricarlo. Il contenuto arriva da Internet: niente e' dato per buono."""
import io
import struct

STEPS = [n << 20 for n in (12, 32, 64)]
SIZE = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def _header(data):
    """({chiave intera: valore}, {tensore: (dimensioni, tipo)}); struct.error se i byte non bastano."""
    f = io.BytesIO(data)

    def one(kind):
        return struct.unpack("<" + kind, f.read(struct.calcsize(kind)))[0]

    def text():
        n = one("Q")
        if n > len(data):
            raise struct.error
        return f.read(n).decode("utf-8", "replace")

    def skip(kind):
        if kind == 8:
            text()
        elif kind == 9:
            inner, n = one("I"), one("Q")
            if inner in SIZE:
                if n > len(data):  # tagliata o falsa: contare fin li' terrebbe occupato il launcher
                    raise struct.error
                f.seek(SIZE[inner] * n, 1)
            else:
                for _ in range(n):
                    skip(inner)
        else:
            f.seek(SIZE[kind], 1)
    if f.read(4) != b"GGUF":
        raise ValueError
    one("I")
    count, keys, meta, tensors = one("Q"), one("Q"), {}, {}
    for _ in range(keys):
        name, kind = text(), one("I")
        if kind == 4:
            meta[name] = one("I")
        else:
            skip(kind)
    for _ in range(count):
        name = text()
        dims = [one("Q") for _ in range(one("I"))]
        tensors[name] = dims, one("I")
        one("Q")
    return meta, tensors


def facts(read):
    """read(n) = i primi n byte. Strati con esperti, quanti hanno gate e up di tipo diverso, se gli esperti hanno dimensioni in piu'. None se non si capisce."""
    for n in STEPS:
        try:
            meta, tensors = _header(read(n))
            break
        except struct.error:
            continue
        except (ValueError, KeyError, RecursionError):
            return None
    else:
        return None
    end = {k.split(".")[-1]: v for k, v in meta.items()}
    draft = end.get("nextn_predict_layers", 0)  # lo strato che propone i token non e' del modello: Strata non lo converte
    trunk = end.get("block_count", 0) - draft if draft else None
    layers = {}
    for name, (dims, kind) in tensors.items():
        p = name.split(".")
        if p[0] == "blk" and p[1:2] and p[1].isdecimal() and p[-2:-1] and p[-2].endswith("_exps") and p[-1] == "weight" and (trunk is None or int(p[1]) < trunk):
            layers.setdefault(int(p[1]), {})[p[-2]] = len(dims), kind
    if not layers:
        return None
    return {"layers": len(layers), "split": sum(x.get("ffn_gate_exps", (0, 0))[1] != x.get("ffn_up_exps", (0, 0))[1] for x in layers.values()),
            "extra_dim": any(n > 3 for x in layers.values() for n, _ in x.values())}
