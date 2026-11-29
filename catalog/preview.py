from dataclasses import dataclass

from catalog.media import ImageAsset, encode_image, load_image
from project import database


@dataclass(frozen=True)
class AnonymousPreview:
    image: ImageAsset

    def to_dict(self):
        return encode_image(self.image)


def build_anonymous_preview(connection, revision):
    return AnonymousPreview(load_image(connection, revision.image_digest))


def get_anonymous_preview(store, photo_id, revision):
    with database(store.path) as connection:
        original = store.get_revision(photo_id, revision, connection)
        return build_anonymous_preview(connection, original)
