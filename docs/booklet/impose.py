"""Impose main.pdf as a fold-in-half booklet on US Letter, landscape, two pages per side.

Print double-sided, flipping on the short edge, at actual size; stack the sheets and fold.
Needs pypdf. The page count must be a multiple of 4.
"""

from pypdf import PageObject, PdfReader, PdfWriter, Transformation

r = PdfReader("main.pdf")
n = len(r.pages)
assert n % 4 == 0, n
w = PdfWriter()
W, H = 792, 612


def sheet(left: int, right: int) -> None:
    p = PageObject.create_blank_page(width=W, height=H)
    for idx, x in ((left, 0), (right, 396)):
        p.merge_transformed_page(r.pages[idx - 1], Transformation().translate(x, 0))
    w.add_page(p)


for i in range(n // 4):
    sheet(n - 2 * i, 1 + 2 * i)  # front of sheet i
    sheet(2 + 2 * i, n - 1 - 2 * i)  # back of sheet i
w.write("Signals from the Ground (booklet).pdf")
