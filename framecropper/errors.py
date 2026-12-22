class UserError(Exception):
    # key is a text in i18n, info fills its blanks

    def __init__(self, key, **info):
        super().__init__(key, info)
        self.key = key
        self.info = info


class Cancelled(Exception):
    pass
