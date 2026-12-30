"""Only some pages of the Rif's side, exactly as they come out in the volume, from a prepared masechet (no preparing, no Rosh):
python3 tools/part_pages.py <library> <prep_X.pkl> <masechet> <from> <to> <out.pdf>   (the volume's page numbers, the Rif opening the volume)
The Rif is laid out whole, so breaks, numbers and heads are the volume's own; good for the first masechet of a volume."""
import os, pickle, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if __name__ == "__main__":
    root, prep, m, a, b, out = sys.argv[1:4] + [int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]]
    from perush import shas, shas_book
    from perush.render import export_pdf
    t0 = time.time()
    shas_book._init(os.path.join(os.path.dirname(shas_book.__file__), "..", "fonts"))
    rosh, rif, comm, cn, al = pickle.load(open(prep, "rb"))
    shas.prepare_masechet = lambda *x, **k: (rosh, rif, comm, cn, [], [], al)
    shas.Book.layout_rosh = lambda self, units: []
    days, first = shas.day_plan(root)
    pages, _rep, info = shas.build_masechet(root, m, first[m], days[m], shas_book.B5, shas_book.SIZES)
    full = out + ".full.pdf"
    export_pdf(shas_book.assemble([m], {m: (pages, _rep, info)}), full, m)
    shas_book.add_front(full, 4)
    import pymupdf
    d = pymupdf.open(full); d.select(range(a - 1, b)); d.save(out, garbage=4, deflate=True); os.remove(full)
    print(m, a, b, out, round(time.time() - t0), "שניות")
