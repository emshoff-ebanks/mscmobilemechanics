# MSC Mobile Mechanics website

Plain HTML, CSS and one small script. There is no build step: edit a file, push, and GitHub Pages serves it.

- `index.html`, `about.html`, `contact.html`: the main pages. `mobile-diagnostics.html`, `mobile-oil-change.html`, `mobile-brake-repair.html`: one page per service, each aimed at one search. The header, footer and request form repeat on every page, so change them in all six.
- `sitemap.xml`: lists every page for search engines. After adding, renaming or removing a page, run `python3 .github/seo/seo_check.py --write-sitemap`. Add `--updated page.html` when a page's content really changed.
- `.github/seo/`: the search check and each page's keywords. It runs on every push and weekly, and opens a GitHub issue when something needs doing.
- `css/site.css`: colors are at the top.
- `js/form.js`: emails each appointment request to the address at the top of the file, through FormSubmit (formsubmit.co). The first request triggers a confirmation email to that address. Someone must click the link in it once, or requests will not arrive.
- `contact-us/`, `about-us/`, `our-services/`, `blog/`, `blog-posts/`: addresses from the old site. Each forwards to the closest new page, so keep them.
- `404.html`: uses addresses from the site root, so it only looks right once the site is on its own domain.

Fonts: Barlow, SIL Open Font License (`fonts/OFL.txt`).
