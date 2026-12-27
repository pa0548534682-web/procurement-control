##the first step 1 of part 2: read the Word procedures and turn them into plain text.

##The model receives this text, not the Word files. The extraction is regular code,
##so nothing is summarized or skipped, and the files are only read, never changed.

##Assumption about the input: everything is written in ordinary paragraphs, and the
##section numbers are typed as text. Tables, page headers, footnotes and Word's
##automatic numbering are not extracted.


from pathlib import Path 
from docx import Document

# This file is in part2/, so its parent's parent is the project folder.
PROCEDURES_FOLDER = Path(__file__).resolve().parent.parent / "assignment_materials (2)" / "procedures"


def read_document(path):
##  Read one Word file.
##  The opening lines (name,version and effective date) are kept,
##  because they help to decide which procedure prevails when two of them conflict.
    return "\n".join(paragraph.text for paragraph in Document(path).paragraphs)


def read_all_procedures(folder):
## Input: folder: path to the folder that holds the .docx files.
##Output: One text with all the procedures, separated by an empty line.
## Raises: ValueError: if the folder has no procedures. Without this check the model
## would get an empty text and answer "not found" to every question, and a
## technical problem would look like a real answer.
  
    # While a document is open, Word keeps a temporary file named "~$..." beside it.
    # It has the same extension but is not a real document, so we skip it.
    # sorted: the same files always produce the same text, in the same order.
    paths = sorted(path for path in folder.glob("*.docx") if not path.name.startswith("~$"))
    if not paths:
        raise ValueError(f"לא נמצאו נהלים בתיקייה {folder}")

    return "\n\n".join(read_document(path) for path in paths)


# Run this file directly to see exactly what text the model will receive.
if __name__ == "__main__":
    print(read_all_procedures(PROCEDURES_FOLDER))