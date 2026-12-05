"""
Generates synthetic dummy fixtures (non-BNCT) in tests/fixtures/ for testing parsers & evaluation:
- sample_runbook.pdf (multi-page PDF with TOC bookmarks, repeating headers/footers, and vector table)
- sample_encrypted.pdf (password-protected PDF)
- sample_scan.pdf (image-only PDF for OCR path)
- sample_empty.pdf (blank PDF for no_text detection)
- sample_sop.docx (Word document with Heading 1/2 chapters and table)
- sample_vlan_matrix.xlsx (Multi-sheet Excel workbook)
- sample_switch.cfg (Network switch configuration with VLAN/interface + dummy secrets)
- sample_topology.vsdx (Visio XML archive with 2 pages)
"""
import os
import zipfile
import fitz
import docx
import openpyxl
from PIL import Image, ImageDraw

FIXTURES_DIR = os.path.dirname(os.path.abspath(__file__))


def build_sample_pdf():
    path = os.path.join(FIXTURES_DIR, 'sample_runbook.pdf')
    doc = fitz.open()
    # 4 pages with repeating header & footer (>60% pages)
    pages_data = [
        (
            '1.1 Pendahuluan Infrastruktur',
            'Dokumen ini menjelaskan prosedur failover jaringan inti dummy pada lingkungan laboratorium.\n'
            'Gateway utama menggunakan IP 10.99.1.1/24 dengan VLAN manajemen 100.'
        ),
        (
            '2.1 Konfigurasi Failover OSPF',
            'Untuk memicu failover jalur cadangan OSPF Area 10, jalankan perintah verifikasi neighbor.\n'
            'Pastikan antarmuka Gi1/0/10 dalam kondisi up/up dan cost link utama bernilai 10.'
        ),
        (
            '2.2 Daftar Perangkat & VLAN Lab',
            'Berikut tabel pemetaan perangkat laboratorium:\n'
        ),
        (
            '3.1 Prosedur Verifikasi Pasca Pemulihan',
            'Setelah jalur utama kembali normal, pastikan tabel routing menampilkan prefix 10.99.20.0/24.\n'
            'Simpan log hasil ping dan traceroute ke arsip tiket pemeliharaan.'
        ),
    ]

    for idx, (heading, body) in enumerate(pages_data, start=1):
        page = doc.new_page(width=595, height=842)
        # Repeating header & footer on all 4 pages (100% > 60%)
        page.insert_text((50, 40), 'LAB INFRASTRUCTURE MANUAL - CONFIDENTIAL HEADER', fontsize=9)
        page.insert_text((50, 90), heading, fontsize=14)
        page.insert_text((50, 125), body, fontsize=11)

        if idx == 3:
            # Draw vector table lines + cells on page 3 so pdfplumber extracts a real table
            y0 = 170
            row_h = 28
            cols = [50, 200, 360, 500]
            rows = [
                ['Perangkat', 'IP Manajemen', 'VLAN'],
                ['SW-LAB-01', '10.99.1.11', '100'],
                ['SW-LAB-02', '10.99.1.12', '200'],
                ['FW-LAB-01', '10.99.1.254', '300'],
            ]
            for r_i, row in enumerate(rows):
                y = y0 + r_i * row_h
                page.draw_line((cols[0], y), (cols[-1], y))
                for c_i, cell_text in enumerate(row):
                    page.insert_text((cols[c_i] + 6, y + 18), cell_text, fontsize=10)
            y_end = y0 + len(rows) * row_h
            page.draw_line((cols[0], y_end), (cols[-1], y_end))
            for cx in cols:
                page.draw_line((cx, y0), (cx, y_end))

        page.insert_text((50, 805), 'Page Footer - Internal Lab Document Only', fontsize=9)

    toc = [
        [1, 'Bab 1 Pendahuluan', 1],
        [2, '1.1 Pendahuluan Infrastruktur', 1],
        [1, 'Bab 2 Failover Jaringan', 2],
        [2, '2.1 Konfigurasi Failover OSPF', 2],
        [2, '2.2 Daftar Perangkat & VLAN Lab', 3],
        [1, 'Bab 3 Verifikasi', 4],
        [2, '3.1 Prosedur Verifikasi Pasca Pemulihan', 4],
    ]
    doc.set_toc(toc)
    doc.save(path)
    doc.close()


def build_encrypted_pdf():
    path = os.path.join(FIXTURES_DIR, 'sample_encrypted.pdf')
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), 'Top secret encrypted dummy content')
    doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw='owner123', user_pw='user123')
    doc.close()


def build_scan_pdf():
    path = os.path.join(FIXTURES_DIR, 'sample_scan.pdf')
    img = Image.new('RGB', (400, 120), color='white')
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), 'SCANNED LAB TEXT VLAN 99', fill='black')
    img_path = os.path.join(FIXTURES_DIR, '_tmp_scan.png')
    img.save(img_path)

    doc = fitz.open()
    page = doc.new_page(width=400, height=120)
    page.insert_image(fitz.Rect(0, 0, 400, 120), filename=img_path)
    doc.save(path)
    doc.close()
    os.remove(img_path)


def build_empty_pdf():
    path = os.path.join(FIXTURES_DIR, 'sample_empty.pdf')
    doc = fitz.open()
    doc.new_page()
    doc.save(path)
    doc.close()


def build_sample_docx():
    path = os.path.join(FIXTURES_DIR, 'sample_sop.docx')
    d = docx.Document()
    d.add_heading('Bab 1 Prosedur Pemeliharaan Switch', level=1)
    d.add_paragraph('Langkah pertama adalah melakukan backup running configuration sebelum maintenance.')
    d.add_heading('1.1 Parameter Koneksi SSH', level=2)
    d.add_paragraph('Gunakan port TCP 22 dengan protokol SSH versi 2 dan timeout sesi 300 detik.')

    tbl = d.add_table(rows=3, cols=3)
    headers = ['Zona', 'Subnet', 'Gateway']
    data = [
        ['Zona Lab A', '10.99.10.0/24', '10.99.10.1'],
        ['Zona Lab B', '10.99.20.0/24', '10.99.20.1'],
    ]
    for c_i, h in enumerate(headers):
        tbl.rows[0].cells[c_i].text = h
    for r_i, row in enumerate(data, start=1):
        for c_i, val in enumerate(row):
            tbl.rows[r_i].cells[c_i].text = val
    d.save(path)


def build_sample_xlsx():
    path = os.path.join(FIXTURES_DIR, 'sample_vlan_matrix.xlsx')
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = 'VLAN_List'
    ws1.append(['VLAN_ID', 'Nama_VLAN', 'Subnet'])
    ws1.append([100, 'MGMT_LAB', '10.99.1.0/24'])
    ws1.append([204, 'DATA_TERMINAL_DUMMY', '10.99.204.0/24'])

    ws2 = wb.create_sheet('Routing_Static')
    ws2.append(['Prefix', 'Next_Hop', 'Deskripsi'])
    ws2.append(['172.16.50.0/24', '10.99.1.254', 'Jalur Server Lab'])
    wb.save(path)


def build_sample_cfg():
    path = os.path.join(FIXTURES_DIR, 'sample_switch.cfg')
    content = (
        "hostname SW-LAB-CORE-01\n"
        "enable secret 5 $1$dummy$hashsecret999\n"
        "snmp-server community LAB_SECRET_RO RO\n"
        "!\n"
        "vlan 204\n"
        " name DUMMY_OPERATIONAL_VLAN\n"
        "!\n"
        "interface GigabitEthernet1/0/24\n"
        " description Uplink ke Distribution Lab\n"
        " switchport mode trunk\n"
        " switchport trunk allowed vlan 100,204\n"
        " ip address 10.99.204.2 255.255.255.0\n"
        "!\n"
        "router ospf 10\n"
        " router-id 10.99.0.1\n"
        " network 10.99.204.0 0.0.0.255 area 60\n"
    )
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)


def build_sample_vsdx():
    path = os.path.join(FIXTURES_DIR, 'sample_topology.vsdx')
    pages_xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<Pages xmlns="http://schemas.microsoft.com/office/visio/2012/main">'
        '<Page ID="0" Name="Topologi Core Lab" NameU="Topologi Core Lab"/>'
        '<Page ID="1" Name="Topologi Access Lab" NameU="Topologi Access Lab"/>'
        '</Pages>'
    )
    page1_xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">'
        '<Shapes>'
        '<Shape ID="1"><Text>SW-LAB-CORE-01 (10.99.1.1)</Text></Shape>'
        '<Shape ID="2"><Text>Trunk VLAN 204 Fiber Link</Text></Shape>'
        '</Shapes>'
        '</PageContents>'
    )
    page2_xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main">'
        '<Shapes>'
        '<Shape ID="3"><Text>SW-LAB-ACCESS-02 Port Gi0/1-24</Text></Shape>'
        '</Shapes>'
        '</PageContents>'
    )
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', '<Types/>')
        zf.writestr('visio/pages/pages.xml', pages_xml)
        zf.writestr('visio/pages/page1.xml', page1_xml)
        zf.writestr('visio/pages/page2.xml', page2_xml)


if __name__ == '__main__':
    build_sample_pdf()
    build_encrypted_pdf()
    build_scan_pdf()
    build_empty_pdf()
    build_sample_docx()
    build_sample_xlsx()
    build_sample_cfg()
    build_sample_vsdx()
    print('All dummy fixtures generated in', FIXTURES_DIR)
