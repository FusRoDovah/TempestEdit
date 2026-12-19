"""Drives LibreOffice. Runs in the Python that comes with LibreOffice, not in the one of TempestEdit.

Start:  python.exe office_worker.py <soffice.exe> <profile folder>
Every line on stdin is a task in JSON, every line on stdout the answer: {"ok": ...} or {"error": ...}.
"""

import json
import os
import subprocess
import sys
import time
import uuid

import uno
import unohelper
from com.sun.star.beans import PropertyValue
from com.sun.star.connection import NoConnectException
from com.sun.star.style.BreakType import PAGE_BEFORE
from com.sun.star.task import ErrorCodeRequest, XInteractionHandler

FORMULAS = 16  # com.sun.star.sheet.CellFlags.FORMULA


class Failure(Exception):
    """A problem with a code that TempestEdit turns into a message."""


class Questions(unohelper.Base, XInteractionHandler):
    """LibreOffice asks for a password here, because nobody sees its dialogs."""

    password_wanted = False

    def handle(self, request):
        if "Password" in type(request.getRequest()).__name__:
            self.password_wanted = True
        for choice in request.getContinuations():
            if choice.queryInterface(uno.getTypeByName("com.sun.star.task.XInteractionAbort")):
                choice.select()
                return


def values(**entries):
    return tuple(PropertyValue(name, 0, value, 0) for name, value in entries.items())


def typed(entries):
    """Filter data: a nested list of properties."""
    return uno.Any("[]com.sun.star.beans.PropertyValue", values(**entries))


def connect(program, profile):
    pipe = "tempestedit-" + uuid.uuid4().hex
    process = subprocess.Popen(
        [program, "-env:UserInstallation=" + uno.systemPathToFileUrl(profile), "--headless", "--nologo",
         "--norestore", "--nodefault", "--nolockcheck", "--nofirststartwizard",
         "--accept=pipe,name=" + pipe + ";urp;"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, creationflags=0x08000000)
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
    end = time.monotonic() + 180  # the first start can be slow, virus scanners look at every file
    while True:
        try:
            context = resolver.resolve("uno:pipe,name=" + pipe + ";urp;StarOffice.ComponentContext")
            return context.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", context)
        except NoConnectException:
            if process.poll() not in (None, 0) or time.monotonic() > end:
                raise
            time.sleep(0.15)


def load(desktop, path, password="", filter="", options=""):
    questions = Questions()
    wanted = {"Hidden": True, "ReadOnly": False, "MacroExecutionMode": 0, "UpdateDocMode": 0,
              "InteractionHandler": questions}
    if password:
        wanted["Password"] = password
    if filter:
        wanted["FilterName"] = filter
    if options:
        wanted["FilterOptions"] = options
    document = None
    try:
        document = desktop.loadComponentFromURL(uno.systemPathToFileUrl(path), "_blank", 0, values(**wanted))
    except Exception:
        if not questions.password_wanted:
            raise Failure("wrong password" if password else "unreadable")
    if questions.password_wanted:
        raise Failure("wrong password" if password else "password")
    if document is None:
        raise Failure("unreadable")
    return document


def store(document, path, filter, options="", data=None):
    wanted = {"FilterName": filter, "Overwrite": True}
    if options:
        wanted["FilterOptions"] = options
    if data:
        wanted["FilterData"] = typed(data)
    document.storeToURL(uno.systemPathToFileUrl(path), values(**wanted))


def convert(desktop, task):
    document = load(desktop, task["source"], task.get("password", ""), task.get("load", ""),
                    task.get("load_options", ""))
    try:
        store(document, task["target"], task["filter"], task.get("options", ""), task.get("data"))
    finally:
        document.close(True)


def merge_texts(desktop, task):
    first, *others = task["sources"]
    document = load(desktop, first)
    try:
        for path in others:
            text = document.Text
            cursor = text.createTextCursor()
            cursor.gotoEnd(False)
            text.insertControlCharacter(cursor, 0, False)  # a new paragraph
            cursor.gotoEnd(False)
            cursor.BreakType = PAGE_BEFORE
            cursor.insertDocumentFromURL(uno.systemPathToFileUrl(path), ())
        store(document, task["target"], task["filter"])
    finally:
        document.close(True)


def free_name(sheets, wanted):
    for sign in "[]*?:/\\":
        wanted = wanted.replace(sign, " ")
    wanted = wanted.strip(" '")[:31] or "Sheet"
    name, number = wanted, 1
    taken = {entry.lower() for entry in sheets.ElementNames}
    while name.lower() in taken:
        number += 1
        ending = " (%d)" % number
        name = wanted[:31 - len(ending)] + ending
    return name


def merge_sheets(desktop, task):
    first, *others = task["sources"]
    document = load(desktop, first)
    try:
        sheets = document.Sheets
        for number, path in enumerate(others, 1):
            other = load(desktop, path)
            try:
                for name in other.Sheets.ElementNames:
                    wanted = task["names"][number] if other.Sheets.Count == 1 else name
                    fitting = free_name(other.Sheets, "tempestedit " + str(number))
                    sheet = other.Sheets.getByName(name)
                    sheet.setName(fitting)
                    place = sheets.importSheet(other, fitting, sheets.Count)
                    sheets.getByIndex(place).setName(free_name(sheets, wanted))
            finally:
                other.close(True)
        store(document, task["target"], task["filter"])
    finally:
        document.close(True)


def fix_foreign_formulas(sheet, others):
    """Formulas that need another sheet keep their result, because that sheet goes away."""
    for area in sheet.queryContentCells(FORMULAS).RangeAddresses:
        for column in range(area.StartColumn, area.EndColumn + 1):
            for row in range(area.StartRow, area.EndRow + 1):
                cell = sheet.getCellByPosition(column, row)
                formula = cell.Formula
                if any(name in formula for name in others):
                    if cell.FormulaResultType2 == 2:  # text
                        cell.String = cell.String
                    else:
                        cell.Value = cell.Value


def split(desktop, task):
    """One file for each sheet or slide. Returns the names."""
    names = []
    document = load(desktop, task["source"], task.get("password", ""))
    sheets = hasattr(document, "Sheets")
    try:
        if sheets:
            names = [name for name in document.Sheets.ElementNames]
        elif hasattr(document, "DrawPages"):
            names = [document.DrawPages.getByIndex(i).Name for i in range(document.DrawPages.Count)]
        else:
            raise Failure("unreadable")
    finally:
        document.close(True)
    for number, name in enumerate(names):
        document = load(desktop, task["source"], task.get("password", ""))
        try:
            if sheets:
                others = [other for other in names if other != name]
                kept = document.Sheets.getByName(name)
                fix_foreign_formulas(kept, others)
                kept.IsVisible = True
                for other in others:
                    document.Sheets.removeByName(other)
            else:
                pages = document.DrawPages
                for index in reversed(range(pages.Count)):
                    if index != number:
                        pages.remove(pages.getByIndex(index))
            store(document, os.path.join(task["folder"], "%d%s" % (number + 1, task["suffix"])), task["filter"])
        finally:
            document.close(True)
        answer({"progress": (number + 1) / len(names)})
    return names


TASKS = {"convert": convert, "merge_texts": merge_texts, "merge_sheets": merge_sheets, "split": split}


def answer(data):
    sys.stdout.write(json.dumps(data) + "\n")
    sys.stdout.flush()


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    desktop = connect(sys.argv[1], sys.argv[2])
    answer({"ok": "ready"})
    for line in sys.stdin:
        task = json.loads(line)
        try:
            answer({"ok": TASKS[task["task"]](desktop, task)})
        except Failure as problem:
            answer({"error": str(problem)})
        except Exception as problem:
            answer({"error": "failed", "details": "%s: %s" % (type(problem).__name__, problem)})


main()
