import os
import struct
from pathlib import Path
from django.core.management.base import BaseCommand
from django.conf import settings


def unescape_po_string(s):
    """Unescape standard PO string literals."""
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    
    # Process common escape sequences
    out = []
    i = 0
    n = len(s)
    while i < n:
        if s[i] == '\\' and i + 1 < n:
            c = s[i + 1]
            if c == 'n':
                out.append('\n')
                i += 2
            elif c == 't':
                out.append('\t')
                i += 2
            elif c == 'r':
                out.append('\r')
                i += 2
            elif c == '"':
                out.append('"')
                i += 2
            elif c == '\\':
                out.append('\\')
                i += 2
            else:
                out.append(c)
                i += 2
        else:
            out.append(s[i])
            i += 1
    return ''.join(out)


def parse_po_file(filepath):
    """Parse a .po file into a dictionary of {msgid: msgstr}."""
    with open(filepath, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    entries = {}
    current_msgid = None
    current_msgstr = None
    state = None

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue

        if line.startswith('msgid '):
            if current_msgid is not None and current_msgstr is not None:
                entries[current_msgid] = current_msgstr
            current_msgid = unescape_po_string(line[6:].strip())
            current_msgstr = None
            state = 'msgid'
        elif line.startswith('msgstr '):
            current_msgstr = unescape_po_string(line[7:].strip())
            state = 'msgstr'
        elif line.startswith('"') and line.endswith('"'):
            content = unescape_po_string(line)
            if state == 'msgid' and current_msgid is not None:
                current_msgid += content
            elif state == 'msgstr' and current_msgstr is not None:
                current_msgstr += content

    if current_msgid is not None and current_msgstr is not None:
        entries[current_msgid] = current_msgstr

    return entries


def generate_mo_binary(entries):
    """
    Generate GNU MO binary file bytes from entries dictionary.
    Format adheres to standard GNU gettext MO file specification:
    - Magic: 0x950412DE
    - Version: 0
    - Number of strings
    - Offset of original strings table
    - Offset of translated strings table
    - Size and offset of hashing table (0, 0)
    """
    keys = sorted(entries.keys())
    num = len(keys)
    orig_table_offset = 28
    trans_table_offset = 28 + num * 8

    header = struct.pack('<Iiiiiii', 0x950412DE, 0, num, orig_table_offset, trans_table_offset, 0, 0)

    orig_data = bytearray()
    trans_data = bytearray()
    orig_table = []
    trans_table = []

    start_orig = trans_table_offset + num * 8
    for k in keys:
        kb = k.encode('utf-8') + b'\x00'
        orig_table.append((len(kb) - 1, start_orig + len(orig_data)))
        orig_data.extend(kb)

    start_trans = start_orig + len(orig_data)
    for k in keys:
        vb = entries[k].encode('utf-8') + b'\x00'
        trans_table.append((len(vb) - 1, start_trans + len(trans_data)))
        trans_data.extend(vb)

    table_bytes = bytearray()
    for length, offset in orig_table:
        table_bytes.extend(struct.pack('<ii', length, offset))
    for length, offset in trans_table:
        table_bytes.extend(struct.pack('<ii', length, offset))

    return header + table_bytes + orig_data + trans_data


class Command(BaseCommand):
    help = "Compiles .po message catalogs into binary .mo files without requiring GNU gettext."

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Scanning for translation catalog files (.po)..."))
        compiled_count = 0

        # Look in LOCALE_PATHS
        locale_paths = getattr(settings, 'LOCALE_PATHS', [settings.BASE_DIR / 'locale'])

        for loc_dir in locale_paths:
            loc_path = Path(loc_dir)
            if not loc_path.exists():
                continue

            for po_file in loc_path.glob('**/*.po'):
                mo_file = po_file.with_suffix('.mo')
                entries = parse_po_file(po_file)
                mo_bytes = generate_mo_binary(entries)

                mo_file.parent.mkdir(parents=True, exist_ok=True)
                with open(mo_file, 'wb') as f:
                    f.write(mo_bytes)

                compiled_count += 1
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Compiled {po_file.relative_to(settings.BASE_DIR)} -> {mo_file.relative_to(settings.BASE_DIR)} ({len(entries)} strings)"
                    )
                )

        if compiled_count == 0:
            self.stdout.write(self.style.WARNING("No .po files found in LOCALE_PATHS."))
        else:
            self.stdout.write(self.style.SUCCESS(f"Successfully compiled {compiled_count} message catalog(s)."))
