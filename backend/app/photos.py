"""Product photos. They live in the database, because a free web host forgets its files at every restart."""
import hashlib
import io

from PIL import Image
from sqlalchemy import case, func, select

from . import models as m


def tidy(data):
    """Any JPEG, PNG or WebP becomes a JPEG on white, at most 900 pixels, without camera details. None if it is not a picture."""
    try:
        im = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        if im.width * im.height > 40_000_000:
            return None
        im = im.convert("RGBA")
        im.thumbnail((900, 900))
        out = Image.new("RGB", im.size, "white")
        out.paste(im, mask=im.getchannel("A"))
        buf = io.BytesIO()
        out.save(buf, "JPEG", quality=86, optimize=True)
        return buf.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def put(db, product, data):
    """Keep this picture for the product. The short mark changes with the picture, so browsers fetch the new one."""
    data = tidy(data)
    if data:
        row = db.scalar(select(m.ProductPhoto).where(m.ProductPhoto.product_id == product.id)) or m.ProductPhoto(product_id=product.id)
        row.data, product.photo = data, hashlib.sha256(data).hexdigest()[:12]
        db.add(row)
    return bool(data)


def small(db, ids, side=260):
    """Photos cut down for a printed list, read one at a time to keep memory low."""
    out, H = {}, m.ProductPhoto
    for at in range(0, len(ids), 50):
        for pid, data in db.execute(select(H.product_id, H.data).where(H.product_id.in_(ids[at:at + 50]))):
            im = Image.open(io.BytesIO(data))
            im.thumbnail((side, side))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            out[pid] = buf.getvalue()
    return out


def link():
    """List column: where the photo is, or nothing."""
    return case((m.Product.photo.is_not(None), func.concat(m.Product.id, "/photo?v=", m.Product.photo)), else_=None)


def link_of(p):
    return f"{p.id}/photo?v={p.photo}" if p.photo else None
