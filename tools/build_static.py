#!/usr/bin/env python3
"""
Robo-Gym · static page builder (SEO)

The site is edited as ONE page: index.html (all sections, EN + IT).
Search engines index better when every section and language has its own
address, so this script turns index.html into 12 static pages:

  en/  en/about/  en/research/  en/facility/  en/people/  en/contact/
  it/  it/chi-siamo/  it/ricerca/  it/laboratorio/  it/persone/  it/contatti/

plus sitemap.xml and robots.txt. Each page contains only its own section and
language, already written into the HTML (team, news, partners, gallery...),
with its own <title>, description, canonical URL, hreflang links and
Open Graph tags. Nothing is loaded from external servers.

Run it again after every change to index.html:

    pip install playwright && playwright install chromium
    python3 tools/build_static.py            # from the site folder

Set SITE below to the final public address of the site (with trailing /).
"""
import os, sys, json, re, pathlib
from xml.sax.saxutils import escape

SITE = os.environ.get("ROBOGYM_SITE", "https://automation-robotics-machines.github.io/robo-gym/")

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "index.html"

VIEWS = ["home", "about", "research", "facility", "people", "contact"]
# hash used by index.html, and public path, per language
HASH = {"en": {"home": "home", "about": "about", "research": "research", "facility": "facility", "people": "people", "contact": "contact"},
        "it": {"home": "inizio", "about": "chi-siamo", "research": "ricerca", "facility": "laboratorio", "people": "persone", "contact": "contatti"}}
def path(lang, view):
    return f"{lang}/" if view == "home" else f"{lang}/{HASH[lang][view]}/"

TITLE = {
    "en": {"home": "Robo-Gym · Human–robot collaboration lab · SUPSI", "about": "About", "research": "Research",
           "facility": "The Facility", "people": "People", "contact": "Contact"},
    "it": {"home": "Robo-Gym · Laboratorio di collaborazione uomo–robot · SUPSI", "about": "Chi siamo", "research": "Ricerca",
           "facility": "Il laboratorio", "people": "Persone", "contact": "Contatti"},
}
LOCALE = {"en": "en_GB", "it": "it_CH"}
PIXEL = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                      "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")

# Runs inside the rendered page: keep one section and one language, make links real.
TRANSFORM = r"""
(args) => {
  const {lang, view, base, paths, other, otherPath, title, closeTxt} = args;
  const d = document;
  d.getElementById('rg-redirect')?.remove();
  d.querySelectorAll('[data-view]').forEach(v => { if (v.getAttribute('data-view') !== view) v.remove(); else v.removeAttribute('hidden'); });
  const drop = lang === 'en' ? 'x-it' : 'x-en', keep = lang === 'en' ? 'x-en' : 'x-it';
  // keep popup data (it builds bilingual markup at click time) by leaving <script> text untouched
  d.querySelectorAll(drop).forEach(e => e.remove());
  d.querySelectorAll(keep).forEach(e => e.replaceWith(...e.childNodes));
  d.querySelectorAll('[data-alt-en]').forEach(im => { im.alt = im.getAttribute('data-alt-' + lang); im.removeAttribute('data-alt-en'); im.removeAttribute('data-alt-it'); });
  d.querySelectorAll('a[data-go]').forEach(a => { a.setAttribute('href', base + paths[a.getAttribute('data-go')]); a.removeAttribute('data-go'); });
  // language switch: buttons -> links to the same page in the other language
  const sw = d.querySelector('.lang');
  if (sw) {
    sw.innerHTML = '';
    for (const L of ['en', 'it']) {
      const a = d.createElement('a');
      a.textContent = L.toUpperCase(); a.setAttribute('lang', L); a.setAttribute('hreflang', L);
      a.setAttribute('href', base + (L === lang ? paths[view] : otherPath));
      if (L === lang) a.setAttribute('aria-current', 'true');
      sw.appendChild(a);
    }
    const st = d.createElement('style');
    st.textContent = '.lang a{font:500 12px/1 var(--mono);letter-spacing:.08em;padding:8px 10px;text-decoration:none;color:var(--ink)}.lang a[aria-current]{background:var(--ink);color:var(--paper)}';
    d.head.appendChild(st);
  }
  // remove the single-page router script; add a tiny lightbox script for the gallery
  d.querySelectorAll('script').forEach(s => { if (s.textContent.includes('var V={home:')) s.remove(); });
  const lb = d.getElementById('lbclose'); if (lb) lb.textContent = closeTxt;
  const s = d.createElement('script');
  s.textContent = "(function(){var lb=document.getElementById('lb'),im=document.getElementById('lbimg'),c=document.getElementById('lbclose'),last=null;if(!lb)return;document.querySelectorAll('#gallery button[data-src]').forEach(function(b){b.addEventListener('click',function(){last=b;im.src=b.getAttribute('data-src');lb.hidden=false;c.focus();});});function x(){lb.hidden=true;if(last)last.focus();}c.addEventListener('click',x);lb.addEventListener('click',function(e){if(e.target===lb)x();});document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!lb.hidden)x();});})();";
  d.body.appendChild(s);
  d.documentElement.lang = lang; d.documentElement.setAttribute('data-lang', lang);
  d.title = title;
  const lead = d.querySelector('[data-view] .pagehead .lead, [data-view] .hero .lead');
  return lead ? lead.textContent.trim().replace(/\s+/g, ' ') : '';
}
"""

def head_extra(lang, view, desc):
    other = "it" if lang == "en" else "en"
    url = SITE + path(lang, view)
    alt = "\n".join(f'<link rel="alternate" hreflang="{L}" href="{SITE + path(L, view)}">' for L in ("en", "it"))
    return f"""<link rel="canonical" href="{url}">
{alt}
<link rel="alternate" hreflang="x-default" href="{SITE}">
<meta property="og:url" content="{url}">
<meta property="og:locale" content="{LOCALE[lang]}">
<meta property="og:locale:alternate" content="{LOCALE[other]}">"""

def short(t, n=158):
    if len(t) <= n: return t
    t = t[:n].rsplit(" ", 1)[0]
    return t.rstrip(",;:–-") + "…"

def main():
    from playwright.sync_api import sync_playwright
    out = ROOT
    src_url = SRC.as_uri()
    exe = os.environ.get("CHROME")
    pages = []
    with sync_playwright() as p:
        b = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        for lang in ("en", "it"):
            other = "it" if lang == "en" else "en"
            for view in VIEWS:
                pg = b.new_page()
                # images/fonts are not needed to build the HTML; answer with a 1px PNG so nothing "fails"
                pg.route("**/img/**", lambda r: r.fulfill(status=200, content_type="image/png", body=PIXEL))
                pg.add_init_script("try{localStorage.setItem('rg-lang','%s')}catch(e){}" % lang)
                pg.goto(src_url + "#" + HASH[lang][view])
                pg.wait_for_timeout(300)
                depth = path(lang, view).count("/")
                base = "../" * depth
                paths = {v: path(lang, v) for v in VIEWS}
                t = TITLE[lang][view] if view == "home" else f"{TITLE[lang][view]} · Robo-Gym · SUPSI"
                lead = pg.evaluate(TRANSFORM, {"lang": lang, "view": view, "base": base, "paths": paths, "other": other,
                                               "otherPath": path(other, view), "title": t,
                                               "closeTxt": "CLOSE ✕" if lang == "en" else "CHIUDI ✕"})
                html = pg.content()
                pg.close()
                if len(lead) < 110:
                    lead += (" Robo-Gym, the human–robot collaboration facility of SUPSI’s ARM Lab in Lugano." if lang == "en"
                             else " La Robo-Gym, il laboratorio di collaborazione uomo–robot dell’ARM Lab della SUPSI a Lugano.")
                desc = short(lead)
                # make asset paths relative to this page's folder (no <base>: it would break in-page #links)
                html = re.sub(r'(\s(?:src|href|data-src)=")(img/|fonts/)', lambda m: m.group(1) + base + m.group(2), html)
                html = html.replace('url("fonts/', f'url("{base}fonts/')
                html = html.replace('src="img/\'', f'src="{base}img/\'')
                html = re.sub(r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{escape(desc, {chr(34): "&quot;"})}">', html, count=1)
                html = re.sub(r'<meta property="og:title" content="[^"]*">', f'<meta property="og:title" content="{escape(t, {chr(34): "&quot;"})}">', html, count=1)
                html = re.sub(r'<meta property="og:description" content="[^"]*">', f'<meta property="og:description" content="{escape(desc, {chr(34): "&quot;"})}">', html, count=1)
                html = re.sub(r'<meta property="og:image" content="([^"]*)">', lambda m: f'<meta property="og:image" content="{SITE + m.group(1)}">', html, count=1)
                html = html.replace("</title>", "</title>\n" + head_extra(lang, view, desc), 1)
                if not html.lstrip().lower().startswith("<!doctype"):
                    html = "<!DOCTYPE html>\n" + html
                f = out / path(lang, view) / "index.html"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(html, encoding="utf-8")
                pages.append((lang, view))
                print("wrote", f.relative_to(out), "·", desc[:60])
        b.close()

    # sitemap with language alternates
    urls = []
    for lang, view in pages:
        alts = "".join(f'\n    <xhtml:link rel="alternate" hreflang="{L}" href="{SITE + path(L, view)}"/>' for L in ("en", "it"))
        urls.append(f"  <url>\n    <loc>{SITE + path(lang, view)}</loc>{alts}\n  </url>")
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + "\n".join(urls) + "\n</urlset>\n", encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}sitemap.xml\n", encoding="utf-8")
    print("wrote sitemap.xml, robots.txt for", SITE)

if __name__ == "__main__":
    main()
