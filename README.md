# MSC Mobile Mechanics website

Plain HTML, CSS and one small script. There is no build step: edit a file, push, and GitHub Pages serves it.

- `index.html`, `about.html`, `contact.html`: the pages. The header, footer and request form repeat on each, so change them in all three.
- `css/site.css`: colors are at the top.
- `js/form.js`: emails each appointment request to the address at the top of the file, through FormSubmit (formsubmit.co). The first request triggers a confirmation email to that address. Someone must click the link in it once, or requests will not arrive.
- `404.html`: uses addresses from the site root, so it only looks right once the site is on its own domain.

Fonts: Barlow, SIL Open Font License (`fonts/OFL.txt`).
