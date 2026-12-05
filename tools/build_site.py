#!/usr/bin/env python3
"""สร้างไฟล์ขึ้นเว็บ GitHub จากเว็บลูกค้า artifact "NB Property" (สำหรับ Claude ใช้ในรอบ "อัพเดตเว็บ")

ใช้:
  python3 tools/build_site.py --files files.json --index index.html --version <artifact version> --out /home/claude/pack

  files.json  = ผลของ list_files ของ artifact 88237838-add3-4a1d-9691-962d5511ceb9 (มี files[].path/sha256)
                หรือรายการ [{"path":..,"sha256":..}, ...]
  index.html  = index.html ตัวจริงที่อ่านด้วย read_file (ห้ามใช้ตัวที่ดาวน์โหลดจาก frame host เพราะมีโค้ด runtime แทรก)
  --version   = version ของ artifact ที่ publish ล่าสุด (เช่น 1796282787-a6fc)

ทำ: ดาวน์โหลดไฟล์ทุกตัว (ยกเว้น index.html) จาก frame host ของ artifact → ตรวจ sha256 ครบทุกไฟล์
    → แก้ index.html ให้เป็นเวอร์ชัน GitHub (BASE + meta og/canonical) → zip → แบ่ง part ละ 3,000,000 ไบต์
    → พิมพ์ sha256 ของ zip และของแต่ละ part (ใช้กับ create_file + site-source.txt)
"""
import argparse, concurrent.futures as cf, hashlib, json, os, re, shutil, subprocess, sys

SLUG = '88237838-add3-4a1d-9691-962d5511ceb9'
SITE = 'https://aitimnb.github.io/nb-property/'
OLD_BASE = "var BASE = 'https://claude.ai/artifact/Hp36mjLX9okrZ1oqkyfvun';"
HEAD = '''
<meta name="description" content="NB Property By Nisachon — รวมบ้าน คอนโด ที่ดิน อาคาร ขาย-เช่า กรุงเทพฯ และปริมณฑล ให้คำปรึกษาฟรีโดยคุณไอติม นิศาชล บัวศศิธารา">
<meta property="og:type" content="website">
<meta property="og:site_name" content="NB Property By Nisachon">
<meta property="og:title" content="NB Property — รวมทรัพย์ ขาย-เช่า กรุงเทพฯ และปริมณฑล">
<meta property="og:description" content="บ้าน คอนโด ที่ดิน อาคารสำนักงาน ขาย-เช่า พร้อมรายละเอียดและรูปครบ · ปรึกษาฟรีกับคุณไอติม">
<meta property="og:url" content="https://aitimnb.github.io/nb-property/">
<meta property="og:image" content="https://aitimnb.github.io/nb-property/thumb.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="canonical" href="https://aitimnb.github.io/nb-property/">
'''
PART = 3_000_000


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--files', required=True)
    ap.add_argument('--index', required=True)
    ap.add_argument('--version', required=True)
    ap.add_argument('--out', default='/home/claude/pack')
    ap.add_argument('--cache', default='', help='โฟลเดอร์เว็บรอบก่อน (ไฟล์ sha ตรงจะคัดลอกแทนดาวน์โหลด)')
    a = ap.parse_args()

    raw = json.load(open(a.files))
    files = raw['files'] if isinstance(raw, dict) else raw
    want = {f['path']: f.get('sha256') for f in files}
    site = os.path.join(a.out, 'site')
    shutil.rmtree(a.out, ignore_errors=True)
    os.makedirs(site)
    base = f'https://{SLUG}.frame.claudeusercontent.com/_f/{a.version}/'

    def get(p):
        if p == 'index.html':
            return 'skip'
        dst = os.path.join(site, p)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        c = os.path.join(a.cache, p) if a.cache else ''
        if c and os.path.exists(c) and want[p] and sha(c) == want[p]:
            shutil.copy(c, dst)
            return 'copy'
        if subprocess.run(['curl', '-fsS', '--retry', '3', '-o', dst, base + p]).returncode:
            return 'FAIL ' + p
        if want[p] and sha(dst) != want[p]:
            return 'BADSHA ' + p
        return 'dl'

    with cf.ThreadPoolExecutor(8) as ex:
        res = list(ex.map(get, want))
    bad = [r for r in res if r.startswith(('FAIL', 'BADSHA'))]
    if bad:
        sys.exit('ไฟล์ไม่ครบ/ไม่ตรง: ' + ', '.join(bad[:10]))

    html = open(a.index, encoding='utf8').read()
    if want.get('index.html') and hashlib.sha256(html.encode('utf8')).hexdigest() != want['index.html']:
        sys.exit('index.html ที่ให้มาไม่ตรงกับ sha ใน files.json — อ่าน index.html ใหม่จาก version เดียวกัน')
    if html.count(OLD_BASE) != 1:
        sys.exit('หา BASE เดิมใน index.html ไม่เจอ — โค้ดเว็บเปลี่ยน ต้องตรวจเอง')
    html = html.replace(OLD_BASE, f"var BASE = '{SITE}';")
    if 'og:url' not in html:
        i = html.index('</title>') + len('</title>')
        html = html[:i] + HEAD + html[i:]
    open(os.path.join(site, 'index.html'), 'w', encoding='utf8').write(html)
    open(os.path.join(site, '.nojekyll'), 'w').close()
    n_ids = len(re.findall(r'"id": "[A-Z]{3}-\d{3}"', html))

    zp = os.path.join(a.out, 'site.zip')
    subprocess.run(['zip', '-q', '-r', '-X', zp, '.'], cwd=site, check=True)
    tag = a.version.split('-')[0][-6:]
    data = open(zp, 'rb').read()
    print(json.dumps({'files': len(want), 'listings': n_ids, 'zip_sha256': hashlib.sha256(data).hexdigest(), 'parts': [
        {'name': f'nb-site-{tag}.zip.part{i:02d}', 'path': os.path.join(a.out, f'nb-site-{tag}.zip.part{i:02d}'),
         'sha256': hashlib.sha256(data[o:o + PART]).hexdigest()} for i, o in enumerate(range(0, len(data), PART))]}, ensure_ascii=False, indent=1))
    for i, o in enumerate(range(0, len(data), PART)):
        open(os.path.join(a.out, f'nb-site-{tag}.zip.part{i:02d}'), 'wb').write(data[o:o + PART])


if __name__ == '__main__':
    main()
