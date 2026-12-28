# MSC Mobile Mechanics website

Plain HTML, CSS and one small script. There is no build step: edit a file, push, and GitHub Pages serves it.

- `index.html`, `about.html`, `contact.html`: the main pages. `mobile-diagnostics.html`, `mobile-oil-change.html`, `mobile-brake-repair.html`: one page per service, each aimed at one search. The header, footer and request form repeat on every page, so change them in all six.
- `sitemap.xml`: lists every page for search engines. When you add, rename or remove a page, update it, and update a page's `lastmod` date when its content changes.
- `css/site.css`: colors are at the top.
- `js/form.js`: emails each appointment request to the address at the top of the file, through FormSubmit (formsubmit.co). The first request triggers a confirmation email to that address. Someone must click the link in it once, or requests will not arrive.
- `404.html`: uses addresses from the site root, so it only looks right once the site is on its own domain.

Fonts: Barlow, SIL Open Font License (`fonts/OFL.txt`).
