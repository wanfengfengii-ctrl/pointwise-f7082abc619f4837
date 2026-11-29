from catalog.media import store_image, validate_image
from catalog.preview import build_anonymous_preview
from project import database, identifier, text


def validate_photo_input(photo_id, image, notes):
    identifier(photo_id, '原片号')
    text(notes, '拍摄说明')
    return validate_image(image)


def record_photo(store, photo_id, image, notes):
    asset = validate_photo_input(photo_id, image, notes)
    with database(store.path, write=True) as connection:
        digest = store_image(connection, asset)
        revision = store.append_revision(connection, photo_id, digest, notes)
        preview = build_anonymous_preview(connection, revision)
        return {'photo_id': photo_id, 'revision': revision.revision, 'preview': preview.to_dict()}
