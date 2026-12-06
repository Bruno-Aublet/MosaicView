"""Fabrique un PDF d'une page par chiffrement (RC4 40 et 128 bits, AES 128
et 256 bits), protégé par un mot de passe propriétaire seulement : il
s'ouvre sans mot de passe, avec des droits limités.
Argument : dossier de sortie."""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
import pymupdf as fitz
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
for name, enc in [("rc4_40", fitz.PDF_ENCRYPT_RC4_40), ("rc4_128", fitz.PDF_ENCRYPT_RC4_128), ("aes_128", fitz.PDF_ENCRYPT_AES_128), ("aes_256", fitz.PDF_ENCRYPT_AES_256)]:
    doc = fitz.open(); p = doc.new_page(); p.insert_text((50, 100), "x", fontsize=40)
    doc.save(os.path.join(out, f"owner_{name}.pdf"), encryption=enc, owner_pw="proprietaire", permissions=fitz.PDF_PERM_ACCESSIBILITY)
    doc.close()
