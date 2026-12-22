"""윈도우 자격 증명 관리자는 한 칸에 1280자까지만 저장돼서 구글 로그인이 저장되지 않아요.
같은 보관함에 여러 칸으로 나눠 저장해요. (파일로 빼거나 밖으로 보내지 않아요)"""
from keyring.backends.Windows import WinVaultKeyring
from keyring.errors import PasswordDeleteError

SIZE = 1000


class SplitKeyring(WinVaultKeyring):
    priority = 9

    def _drop(self, service, user, start):
        i = start
        while super().get_password(f"{service}#{i}", user) is not None:
            super().delete_password(f"{service}#{i}", user)
            i += 1
        return i > start

    def get_password(self, service, user):
        n = super().get_password(f"{service}#n", user)
        if n is None:
            return super().get_password(service, user)
        parts = [super(SplitKeyring, self).get_password(f"{service}#{i}", user) for i in range(int(n))]
        return None if None in parts else "".join(parts)

    def set_password(self, service, user, password):
        parts = [password[i:i + SIZE] for i in range(0, len(password), SIZE)] or [""]
        for i, part in enumerate(parts):
            super().set_password(f"{service}#{i}", user, part)
        super().set_password(f"{service}#n", user, str(len(parts)))
        self._drop(service, user, len(parts))

    def delete_password(self, service, user):
        if super().get_password(f"{service}#n", user) is None:
            raise PasswordDeleteError("저장된 로그인이 없어요")
        super().delete_password(f"{service}#n", user)
        self._drop(service, user, 0)
