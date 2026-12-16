from django.conf import settings

if settings.DEMO:
    from django.db import transaction
else:
    from django_mongodb_backend import transaction


def public_id(value):
    return value if isinstance(value, int) else str(value)


class RecordId:
    regex = r"[0-9]+" if settings.DEMO else r"[0-9a-fA-F]{24}"

    def to_python(self, value):
        if settings.DEMO:
            return int(value)
        from bson import ObjectId

        return ObjectId(value)

    def to_url(self, value):
        return str(value)
