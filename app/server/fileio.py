"""Écritures atomiques (fichier temporaire + renommage) et copies compatibles Wine."""
import os
import shutil
import tempfile


def atomic_write(path, data: bytes):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def copy_file(src, dst):
    """Copie simple : jamais shutil.copy2/copyfile (CopyFile2 non implémenté sous Wine)."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(src, "rb") as a, open(dst, "wb") as b:
        shutil.copyfileobj(a, b, 1024 * 1024)


# ----------------------------------------------------------------------- garde-fous des fichiers reçus (D-079)
MAX_TABLE_FILE = 60 * 1024 * 1024           # extrait SI, liste d'activité, Excel v1.8 (le SI actuel : < 5 Mo)
MAX_TABLE_UNZIPPED = 600 * 1024 * 1024      # contenu décompressé d'un .xlsx
MAX_ZIP_MEMBER = 500 * 1024 * 1024          # une pièce dans le ZIP des pièces
MAX_RATIO = 200                             # compression anormale (« bombe zip ») au-delà de 20 Mo décompressés


def _check_zip_infos(infos, total_max=None, label="fichier"):
    total = 0
    for i in infos:
        if i.is_dir():
            continue
        total += i.file_size
        if i.file_size > MAX_ZIP_MEMBER:
            raise ValueError(f"« {os.path.basename(i.filename)} » est trop volumineux "
                             f"({i.file_size // 2**20} Mo décompressés).")
        if i.file_size > 20 * 2**20 and i.file_size > MAX_RATIO * max(1, i.compress_size):
            raise ValueError(f"Le {label} contient un élément anormalement compressé : import refusé par sécurité.")
        if total_max and total > total_max:
            raise ValueError(f"Le {label} est trop volumineux une fois décompressé.")


def check_table_upload(data: bytes, label="fichier"):
    """Tableau Excel / CSV reçu du navigateur : taille et contenu décompressé bornés."""
    import io
    import zipfile
    if len(data) > MAX_TABLE_FILE:
        raise ValueError(f"Le {label} est trop volumineux ({len(data) // 2**20} Mo ; 60 Mo au plus).")
    if data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                _check_zip_infos(z.infolist(), MAX_TABLE_UNZIPPED, label)
        except zipfile.BadZipFile:
            raise ValueError(f"Le {label} est endommagé (archive illisible).") from None
    return data


def check_zip_file(path):
    """ZIP des pièces : chaque pièce bornée, détection des archives piégées (aucune limite sur le total)."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            _check_zip_infos(z.infolist(), None, "fichier ZIP")
    except zipfile.BadZipFile:
        raise ValueError("Le fichier ZIP est endommagé ou n'est pas un ZIP.") from None
