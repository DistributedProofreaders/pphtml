#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
    pphtml.py
"""

# pylint: disable=C0103, R0912, R0915
# pylint: disable=too-many-instance-attributes, too-many-locals, no-self-use

import argparse
import itertools
import json
import os
import sys
from html import unescape
from html.parser import HTMLParser
from time import strftime

from PIL import Image  # from pip install pillow
import regex as re  # for unicode support  (pip install regex)
import roman  # for pphtml


class ImageAltParser(HTMLParser):
    """Keep img alt text separate from file references, including across lines."""

    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self.images.append((self.getpos(), self.get_starttag_text(), dict(attrs)))

    def reference_lines(self, text):
        # Scan whole attributes so an " alt=" inside src or title stays intact.
        attribute = re.compile(r"""\s([^\s=/>]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""")
        starts = [0] + [m.end() for m in re.finditer("\n", text)]
        parts = []
        cursor = 0
        for (line, column), raw, attrs in self.images:
            if not attrs.get("alt"):
                continue
            offset = starts[line - 1] + column
            for match in attribute.finditer(raw):
                if match[1].lower() == "alt":
                    parts.append(text[cursor:offset + match.start(2)])
                    parts.append(" " + "\n" * match[2].count("\n"))
                    cursor = offset + match.end(2)
        parts.append(text[cursor:])
        return "".join(parts).splitlines()


class MyHTMLParser(HTMLParser):

    def __init__(self):
        super().__init__()
        self.theoutline = ["[info] document heading outline"]
        self.thetag = ""
        self.showh = False

    def handle_starttag(self, tag, attrs):
        if tag in "h1h2h3h4h5h6":
            self.thetag = tag + ": "
            self.showh = True

    def handle_data(self, data):
        if self.showh:
            self.thetag = self.thetag + " " + data

    def handle_endtag(self, tag):
        if tag in "h1h2h3h4h5h6":
            self.showh = False
            self.thetag = self.thetag.rstrip()
            self.thetag = re.sub(r'\s+', ' ', self.thetag)
            m = re.match(r'h(\d)', self.thetag)
            if m:
                indent = "  " * int(m.group(1))
                self.theoutline.append("     " + indent + self.thetag)


class Pphtml:
    """
    main class for pphtml
    """

    def __init__(self, args):
        """
        class initialization
        """
        self.t = []  # report
        self.wb = []  # working (wrapped) text
        self.wbuf = ""  # unwrapped text as string
        self.srcfile = args["infile"]
        self.outfile = args["outfile"]
        self.verbose = args["verbose"]
        self.root = os.path.dirname(os.path.realpath(__file__))
        self.sdir = ""  # to find the images
        self.encoding = ""
        self.NOW = strftime("%A, %Y-%m-%d %H:%M:%S")
        self.VERSION = "2025.05.29"
        self.onlyfiles = []  # list of files in images folder
        self.filedata = []  # string of image file information
        self.fsizes = []  # image tuple sorted by decreasing size
        self.links = {}
        self.targets = {}
        self.udefcss = {}  # user defined CSS
        self.usedcss = {}  # CSS used by user
        self.errormessage = ""  # for unwrap failure
        self.ranges_arabic = []
        self.ranges_roman = []

    def crash(self):
        self.saveReport()
        sys.exit(1)

    def fatal(self, message):
        """
        display (fatal) error and exit
        """
        sys.stderr.write("error: " + message + "\r\n")
        sys.exit(1)

    def ap(self, s):
        """
        appends one line to report
        """
        self.t.append(s)

    def apl(self, thelist):
        """
        appends list of lines to report
        """
        for line in thelist:
            self.t.append(line)

    def loadFile(self):
        """
        load source file
        """
        empty = re.compile("^$")
        try:
            self.wbuf = open(self.srcfile, "r", encoding="UTF-8").read()
            self.encoding = "UTF-8"
            # remove BOM on first line if present
            t = ":".join("{0:x}".format(ord(c)) for c in self.wbuf[0])
            if t[0:4] == "feff":
                if len(self.wbuf[0]) > 1:
                    self.wbuf[0] = self.wbuf[0][1:]
                else:
                    self.wbuf = self.wbuf[1:]
        except UnicodeDecodeError:
            self.wbuf = open(self.srcfile, "r", encoding="Latin-1").read()
            self.encoding = "Latin-1"
        except:  # pylint: disable=bare-except
            self.fatal("loadFile: cannot open source file {}".format(self.srcfile))
        self.wb = self.wbuf.split("\n")
        self.wb = [s.rstrip() for s in self.wb]
        self.image_alts = ImageAltParser()
        self.image_alts.feed(self.wbuf)
        self.image_alts.close()

        self.wb.append("")  # ensure file end
        while empty.match(self.wb[-1]):
            self.wb.pop()
        self.sdir = os.path.split(self.srcfile)[0]  # source directory (./images)
        if self.sdir == "":
            self.sdir = "."  # if we are running this in the same folder

    def limit(self, s, lnt):
        """
        process limit
        """
        if len(s) > lnt:
            s = s[:lnt] + "..."
        return s

    def miscChecks(self):
        """
        miscellaneous checks
        """
        self.ap("Miscellaneous checks")

        count = 0
        for line in self.wb:
            m = re.search("<table", line)
            if m:
                count += 1
        self.ap("  number of tables: {}".format(count))

        count = 0
        eflag = ""
        for line in self.wb:
            m = re.search("<h2", line)
            if m:
                count += 1
        if count == 0:
            eflag = "ERROR: "
        self.ap(
            "  {}number of h2 tags (usually chapters; should be > 0): {}".format(
                eflag, count
            )
        )

        count = 0
        for line in self.wb:
            m = re.search("<h3", line)
            if m:
                count += 1
        self.ap("  number of h3 tags (usually sections): {}".format(count))

        self.ap("  pixels used for sizing (images and borders only):")
        for line in self.wb:
            m = re.search(r"\d ?px", line)
            if m:
                self.ap("    {}".format(line))

        count = 0
        adh = []
        eflag = ""
        for line in self.wb:
            # ignore HTML comments (typically from ppgen)
            if "<!--" not in line and "-->" not in line and "--" in line:
                count += 1
                adh.append(line)
        if count != 0:
            eflag = "WARNING: "
        if count > 0:
            self.ap(
                '  {}lines with "--" instead of "—" (should be 0): {}'.format(
                    eflag, count
                )
            )
            for line in adh:
                self.ap("  {}".format(line))

    # --------------------------------------------------------------------------------------

    def scanImages(self):
        """
        image folder consistency
        filenames must be lower case and contain no spaces
        """
        r = []
        r.append("[pass] image folder consistency tests")
        for filename in self.onlyfiles:
            if " " in filename:
                r.append("  filename '{}' contains spaces".format(filename))
                r[0] = re.sub("pass", "☰FAIL☷", r[0])
            if re.search(r"\p{Lu}", filename):
                r.append("  filename '{}' not all lower case".format(filename))
                r[0] = re.sub("pass", "☰FAIL☷", r[0])

        # we have list of all files in self.onlyfiles
        # make sure all are images
        for filename in self.onlyfiles:
            try:
                with Image.open(self.sdir + "/images/" + filename) as im:
                    self.filedata.append(
                        "{}|{}|{}|{}".format(
                            filename, im.format, "%dx%d" % im.size, im.mode
                        )
                    )
            except IOError:
                r.append("  file '{}' is not an image".format(filename))
                r[0] = re.sub("pass", "☰FAIL☷", r[0])

        # information about all images are in self.filedata
        # verify image files are jpg (reported as JPEG), png, or svg
        for fd in self.filedata:
            t = fd.split("|")
            if t[1] not in ("JPEG", "PNG", "SVG"):
                r.append("  file '{}' is of type {}".format(t[0], t[1]))
                r[0] = re.sub("pass", "☰FAIL☷", r[0])
        self.apl(r)

    def allImagesUsed(self, lines):
        """
        verify all images in the HTML folder used in the HTML
        """
        r = []
        r.append("[pass] all images in the images folder used in the HTML")
        count_images = 0
        count_references = 0
        for fdata in self.filedata:
            t = fdata.split("|")[0]
            count_images += 1
            isUsed = False
            for line in lines:
                if t in line:
                    count_references += 1
                    isUsed = True
                    break
            if not isUsed:
                r.append("  image '{}' in images folder not used in HTML".format(t))
                r[0] = re.sub("pass", "☰warn☷", r[0])
        r[0] = r[0] + " ({} images)".format(count_images)
        self.apl(r)

    def allTargetsAvailable(self, lines):
        """
        verify all target images in HTML available in images folder
        """
        r = ["[pass] all target images in HTML available in images folder"]

        for line in lines:
            m = re.search(r"[\p{L}-_\d]+\.(jpg|jpeg|png|svg)", line)
            if m:
                filename = m[0]
                foundit = False
                for u in self.filedata:
                    fn = u.split("|")[0]
                    if fn == filename:
                        foundit = True
                        break
                if not foundit:
                    r.append(
                        "  image '{}' referenced in HTML, but not found in images folder".format(
                            filename
                        )
                    )
                    r[0] = re.sub("pass", "☰FAIL☷", r[0])
        self.apl(r)

    def allImages200k(self):
        """
        warn if any image larger than 200K
        show size of any > 100K
        """
        r = ["[info] image file sizes"]
        for fdata in self.filedata:
            fname = fdata.split("|")[0]
            fsize = os.path.getsize(self.sdir + "/images/{}".format(fname))
            self.fsizes.append([fname, fsize])
        self.fsizes.sort(key=lambda tup: tup[1], reverse=True)
        under256K = []
        above256K = []
        above1M = []
        for item in self.fsizes:
            if item[1] > 256 * 1024 and item[1] < 1024 * 1024:
                above256K.append(item)
            if item[1] <= 256 * 1024:
                under256K.append(item)
            if item[1] >= 1024 * 1024:
                above1M.append(item)
        if len(under256K) > 0:
            for t in under256K:
                s = "{} ({}K)".format(t[0], int(t[1]/1024))
                r.append("  {}".format(s))
        if len(above256K) > 0:
            for t in above256K:
                s = "{} (☱{}K☷)".format(t[0], int(t[1]/1024))
                r.append("  {}".format(s))
        if len(above1M) > 0:
            for t in above1M:
                s = "{} (☰{}K☷)".format(t[0], int(t[1]/1024))
                r.append("  {}".format(s))
        self.apl(r)

    def imageSummary(self):
        """
        (if verbose), show all image data
        codes in fourth column:
            1 (1-bit pixels, black and white, stored with one pixel per byte)
            L (8-bit pixels, black and white)
            P (8-bit pixels, mapped to any other mode using a color palette)
            RGB (3x8-bit pixels, true color)
            RGBA (4x8-bit pixels, true color with transparency mask)
            CMYK (4x8-bit pixels, color separation)
            YCbCr (3x8-bit pixels, color video format)
            LAB (3x8-bit pixels, the L*a*b color space)
            HSV (3x8-bit pixels, Hue, Saturation, Value color space)
            I (32-bit signed integer pixels)
            F (32-bit floating point pixels)
        """
        ity = {"1": "(1-bit pixels, black and white, stored with one pixel per byte)",
               "L": "(8-bit pixels, black and white)",
               "P": "(8-bit pixels, mapped to any other mode using a color palette)",
               "RGB": "(3x8-bit pixels, true color)",
               "RGBA": "(4x8-bit pixels, true color with transparency mask)",
               "CMYK": "(4x8-bit pixels, color separation)",
               "YCbCr": "(3x8-bit pixels, color video format)",
               "LAB": "(3x8-bit pixels, the L*a*b color space)",
               "HSV": "(3x8-bit pixels, Hue, Saturation, Value color space)",
               "I": "(32-bit signed integer pixels)", "F": "(32-bit floating point pixels)"}

        r = ["[info] image summary"]
        for t in self.filedata:
            u = t.split("|")
            if u[3] in ity:
                mappedu3 = ity[u[3]]
            else:
                mappedu3 = u[3]
            r.append("    {}, {}, {} {}".format(u[0], u[2], u[1], mappedu3))
        self.apl(r)

    def coverImage(self):
        """
        cover image width should be >=1600 px and height should be >= 2560 px
        https://www.pgdp.net/wiki/DP_Official_Documentation:PP_and_PPV/Post-Processing_FAQ#Cover_image
        """
        r = ["[pass] cover image dimensions check"]
        for t in self.filedata:
            u = t.split("|")
            if u[0] in ("cover.jpg", "cover.png"):
                width, height = u[2].split("x")
                if (int(width) <= int(height)):
                    if int(width) < 1600 or int(height) < 2560:
                        r[0] = re.sub("pass", "☰warn☷", r[0])
                        r.append(
                            f"       {u[0]} too small (actual: {width} ✕ {height}, min: 1600 ✕ 2560 recommended)"
                        )
                elif int(width) < 2560 or int(height) < 1600:
                        r[0] = re.sub("pass", "☰warn☷", r[0])
                        r.append(
                            f"       {u[0]} too small (actual: {width} ✕ {height}, min: 2560 ✕ 1600 recommended)"
                        )
        self.apl(r)

    def otherImage(self):
        """
        if not the cover, then max dimension must be <= 5000x5000
        """
        r = ["[pass] other image dimensions check"]
        for t in self.filedata:
            u = t.split("|")
            if u[0] not in ("cover.jpg", "cover.png"):
                width, height = u[2].split("x")
                if int(width) > 5000:
                    r[0] = re.sub("pass", "☰warn☷", r[0])
                    r.append(
                        "       {} dimension error (width {}px &gt; 5000px)".format(
                            u[0], width
                        )
                    )
                if int(height) > 5000:
                    r[0] = re.sub("pass", "☰warn☷", r[0])
                    r.append(
                        "       {} dimension error (height {}px &gt; 5000px)".format(
                            u[0], height
                        )
                    )
        self.apl(r)

    def imageTests(self):
        """
        consolidated image tests
        """
        self.ap("")
        t = "image tests"
        self.ap("----- {} ".format(t) + "-" * (73 - len(t)))

        # find filenames of all the images.
        mypath = self.sdir + "/images"
        if not os.path.isdir(mypath):
            self.ap("  *** no images folder found ***")
            return
        self.onlyfiles = [
            f for f in os.listdir(mypath) if os.path.isfile(os.path.join(mypath, f))
        ]

        self.scanImages()
        lines = self.image_alts.reference_lines(self.wbuf)
        self.allImagesUsed(lines)
        self.allTargetsAvailable(lines)
        self.allImages200k()
        self.coverImage()
        self.otherImage()
        if self.verbose:
            self.imageSummary()

    # --------------------------------------------------------------------------------------

    def cleanExt(self):
        """
        report and remove external links of the form:
        href="https://www.gutenberg.org/files/55587/55587-h/55587-h.htm#Page_165"
        ignore boilerplate links similar to:
            "https://www.gutenberg.org", "https://www.gutenberg.org/donate"
        """
        r = []
        reported = False
        count_ext = 0
        for i, line in enumerate(self.wb):
            m = re.search(r'<a href=([\'"]https?://.*?)>.*?</a>', line)
            m1 = re.search(r'[\'"]https?://www.gutenberg.org[\'"]>', line)
            m2 = re.search(r'[\'"]https?://www.gutenberg.org/donate/?[\'"]>', line)
            if m:
                if m1 or m2: # ignore boilerplate links
                    continue
                if not reported:
                    r.append("[info] unexpected external links present")
                    reported = True
                if count_ext <= 10:
                    r.append("  " + m.group(1))
                if count_ext == 11:
                    r.append("  (more external links not reported)")
                count_ext += 1
                # del self.wb[i]  # remove line containing external link
                self.wb[i] = re.sub(m.group(0), "", self.wb[i])
        if not reported:
            r.append("[pass] external links check")
        self.apl(r)

    def documentInfo(self):
        """
        Section to contain general document information
        """
        self.ap("")
        t = "document info"
        self.ap("----- {} ".format(t) + "-" * (73 - len(t)))
        self.findPageRanges()


    def findPageRanges(self):
        """
        Find ranges of page locations for later reporting
        """
        r = []
        pages_arabic = []
        pages_roman = []

        # Look for <a>, <div>, <span> with 'id' attribute; \3 is the match
        pat1 = re.compile(r"""<(a|div|span)\s+[^>]*\bid=["'](page|pg)_?([\divxlcdm]+)["']""",
                          re.IGNORECASE)
        # Alternately: look for span class=pagenum; \1 is the match
        pat2 = re.compile(r"""<span\s+[^>]*\bclass=["']pagenum['"].*>([^<]+)</span""",
                          re.IGNORECASE)

        for line in self.wb:
            m = pat1.search(line)
            if m:
                if m.group(3).isnumeric():
                    pages_arabic.append(int(m.group(3)))
                else:
                    try:
                        n = roman.fromRoman(m.group(3))
                        pages_roman.append(m.group(3))
                    except roman.InvalidRomanNumeralError:
                        # we tried...
                        continue

                # don't check the same line again if it already matched
                continue

            m = pat2.search(line)
            if m:
                text = m.group(1)
                text = text.replace("Page_", "")
                text = text.replace("page_", "")
                text = text.replace("page", "")
                text = text.replace("[", "")
                text = text.replace("]", "")
                text = text.replace("p.", "")
                text = text.replace("P.", "")
                text = text.replace("Pg.", "")
                text = text.replace("Pg", "")
                text = text.strip()

                if m.group(1).isnumeric():
                    pages_arabic.append(int(m.group(1)))
                else:
                    try:
                        n = roman.fromRoman(m.group(1))
                        pages_roman.append(m.group(1))
                    except roman.InvalidRomanNumeralError:
                        # we tried...
                        continue

        # Create ranges
        # Uses Python magic to go from [1,2,5,6,7] to [[1,2],[5,7]]

        # Arabic
        R = (list(x) for _, x in itertools.groupby(pages_arabic, lambda x, c=itertools.count(): next(c)-x))
        self.ranges_arabic = [[r[0], r[-1]] for r in R]
        last = -1
        for myrange in self.ranges_arabic:
            page_l, page_h = myrange

            if page_h == last:
                myrange.append("Page (or set of pages) is duplicated")
            elif page_h < last:
                myrange.append("Page (or set of pages) is out of sequence")
            else:
                myrange.append(None)

            last = page_h

        # Roman
        R = (list(x) for _, x in itertools.groupby(pages_roman, lambda x, c=itertools.count(): next(c)-roman.fromRoman(x.upper())))
        self.ranges_roman = [[r[0], r[-1]] for r in R]
        last = -1
        for myrange in self.ranges_roman:
            page_l, page_h = myrange

            if roman.fromRoman(page_h.upper()) == last:
                myrange.append("Page (or set of pages) is duplicated")
            elif roman.fromRoman(page_h.upper()) < last:
                myrange.append("Page (or set of pages) is out of sequence")
            else:
                myrange.append(None)

            last = roman.fromRoman(page_h.upper())

        # render found page ranges list (roman)
        _rbuf = []
        for _r in self.ranges_roman:
            if _r[0] == _r[1]:
                _rbuf.append(_r[0])
            else:
                _rbuf.append(f"{_r[0]}–{_r[1]}")
        r.append(f"[info] page numbers ( roman): {', '.join(_rbuf)}")

        # render found page ranges list (arabic)
        _abuf = []
        for _a in self.ranges_arabic:
            if _a[0] == _a[1]:
                _abuf.append(str(_a[0]))
            else:
                _abuf.append(f"{_a[0]}–{_a[1]}")
        r.append(f"[info] page numbers (arabic): {', '.join(_abuf)}")

        self.apl(r)

    def linkToCover(self):
        """
        either: provide a link in the document head, or
        put an id of coverpage on the img tag
        """
        r = ["[pass] link to cover image for epub"]  # place to build result message

        # any of these will retain the pass message
        # <img src='images/mycover.jpg' alt='' id='coverpage' />
        # <link rel="icon" href="images/thecover.jpg" type="image/x-cover">
        # an image in images folder named cover.jpg or cover.png
        coverlink = False
        i = 0
        while i < len(self.wb):
            m = re.search("id=['\"]coverpage['\"]", self.wb[i])
            if m:
                coverlink = True
                r[0] += " (using coverlink id on image)"
                break
            m = re.search("rel=['\"]icon['\"]", self.wb[i])
            if m:
                coverlink = True
                r[0] += " (using link rel='icon')"
                break
            i += 1
        for t in self.filedata:
            u = t.split("|")
            if u[0] == "cover.jpg" or u[0] == "cover.png":
                coverlink = True
                r[0] += f" (found {u[0]} in images folder)"
        if not coverlink:
            r[0] = re.sub("pass", "☰FAIL☷", r[0])
        self.apl(r)

    def linkCounts(self):
        r = []
        r2 = []
        reported = False
        for k, v in self.links.items():
            lines = dict.fromkeys(v.split())
            if len(lines) >= 2:
                if not reported:
                    r2.append("[☰warn☷] identical targets from multiple lines")
                    reported = True
                numbers = " ".join(str(int(i) + 1) for i in lines)
                r2.append(f"  {k} linked from lines {numbers}")
        if len(r2) > 5:
            r.append(
                "[info] file appears to have an index. not reporting reused targets"
            )
        else:
            r = r + r2

        imagelink_count = 0
        oneiscover = ""
        for _, line in enumerate(self.wb):
            therefs = re.findall(r'href\s*=\s*["\']images/(.*?)["\']', line)
            for theref in therefs:
                if "cover." in theref:
                    oneiscover = theref
                imagelink_count += 1
        if imagelink_count > 0:
            if oneiscover:
                t001 = "links"
                if imagelink_count == 1:
                    t001 = "link"
                r.append(
                    "[info] file has {} {} to images (including {})".format(
                        imagelink_count, t001, oneiscover
                    )
                )
            else:
                r.append("[info] file has {} links to images".format(imagelink_count))
        self.apl(r)

    def findLinks(self):
        """
        internal links
           <a href="#CHAPTER_I">Phil and Serge</a>
         find links. create a hash table
         key=link target name
         value=line number the link occurs (or numbers)
        """
        r = []
        link_count = 0
        for i, line in enumerate(self.wb):
            therefs = re.findall(r'href\s*=\s*["\']#(.*?)["\']', line)
            for theref in therefs:
                link_count += 1
                tgt = theref
                # have a link. put it in links map
                if tgt in self.links:
                    self.links[tgt] = "{} {}".format(self.links[tgt], i)
                else:
                    self.links[tgt] = "{}".format(i)

        r.append(
            "[info] file has {} internal links to {} expected targets".format(
                link_count, len(self.links)
            )
        )
        self.apl(r)

    def findTargets(self):
        """
        find internal targets
        key=link target name
        value=line number where the target occurs (must be only one)
        """
        r = []
        reported = False
        id_count = 0
        for i, line in enumerate(self.wb):
            if "<meta" in line:
                continue
            theids = re.findall(r'id\s*=\s*["\'](.*?)["\']', line)
            for theid in theids:
                id_count += 1
                # have a link. put it in links map
                # format is self.targets["ch1"] = "214"
                # says the target "ch1" is on line "214"
                # if the target "ch1" is on multiple lines,
                # self.targets["ch1"] = "214 378"
                if theid in self.targets:
                    self.targets[theid] = "{} {}".format(self.targets[theid], i)
                else:
                    self.targets[theid] = "{}".format(i)

        # allow name='' as an alternate to id=''
        for i, line in enumerate(self.wb):
            if "<meta" in line:
                continue
            theids = re.findall(r'name\s*=\s*["\'](.*?)["\']', line)
            for theid in theids:
                if theid in self.targets:
                    # the id might already be in the map if it's there from an id=
                    # it's common: id='ch1" name='ch1'
                    # if it's a target on the same line, ignore it.
                    if str(i) not in self.targets[theid]:
                        self.targets[theid] = "{} {}".format(self.targets[theid], i)
                else:
                    self.targets[theid] = "{}".format(i)

        for k, v in self.targets.items():
            # if there is a space then we have multiple targets, which is an error
            t = v.split(" ")
            if len(t) > 1:
                if not reported:
                    r.append("[☰FAIL☷] duplicate targets")
                    reported = True
                r.append("  {} duplicate target on lines {}".format(k, v))
        r.append("[info] file has {} actual internal targets".format(len(self.targets)))
        self.apl(r)

    def doResolve(self):
        """
        every link must go to one link target that exists (or flag missing link target)
        every target should come from one or more links (or flag unused target)
        """
        r = []
        reported = False
        r.append("[pass] all links resolve to correct target")
        alllinks = list(self.links.keys())
        alltargets = list(self.targets.keys())
        for alink in alllinks:
            if alink not in alltargets:
                if not reported:
                    r[0] = re.sub("pass", "☰FAIL☷", r[0])
                    reported = True
                thelines = self.links[alink].split(" ")
                firstline = int(thelines[0]) + 1
                r.append(
                    "  target {} referenced from line {} not found".format(
                        alink, firstline
                    )
                )
        self.apl(r)

        r2 = []
        reported = 0
        report_limit = 20
        r2.append("[pass] all targets referenced by one or more href")
        alltargets = list(self.targets.keys())
        alllinks = list(self.links.keys())
        stmp = ""
        for atarget in alltargets:
            if atarget not in alllinks:
                if reported == 0:
                    r2[0] = "[info] targets not referenced with href"
                if reported == report_limit:
                    stmp = stmp[:-2] + " ... more not reported" + "  "
                    reported += 1
                    continue
                if reported > report_limit:
                    continue
                stmp += "{}, ".format(atarget)
                if len(stmp) > 60:
                    r2.append("  {}".format(stmp[:-2]))
                    stmp = ""
                reported += 1
        if stmp != "": # the final line of the targets report
            r2.append("  {}".format(stmp[:-2]))
        self.apl(r2)

    def linkTests(self):
        """
        consolidated link tests
        """
        self.ap("")
        t = "link tests"
        self.ap("----- {} ".format(t) + "-" * (73 - len(t)))

        self.cleanExt()
        self.linkToCover()
        self.findLinks()
        self.linkCounts()
        self.findTargets()
        self.doResolve()

    # --------------------------------------------------------------------------------------

    def h1Title(self):
        """
        title check
        find what's in <title> and compare to what's in <h1>
        """
        r = []
        c_title = 0
        c_h1 = 0
        t1 = t2 = ""
        i = 0
        while i < len(self.wb):
            line = self.wb[i]

            m1 = re.search(r"<title>", line)
            if m1:
                s = ""
                while "</title>" not in self.wb[i]:
                    s += self.wb[i]
                    i += 1
                s += self.wb[i]
                m1 = re.search(r"<title>(.*?)<\/title>", s)
                if m1:
                    t1 = m1.group(1)
                t1 = re.sub("  +", " ", t1.strip())
                c_title += 1

            m1 = re.search(r"<h1", line)
            if m1:
                s = ""
                try:
                    while "</h1>" not in self.wb[i]:
                        s += self.wb[i]
                        i += 1
                except:
                    r.append("FATAL: no &lt;/h1> found")
                    self.apl(r)
                    self.crash()
                s += self.wb[i]
                m1 = re.search(r"<h1.*?>(.*?)<\/h1>", s)
                if m1:
                    t2 = m1.group(1)
                    t2 = re.sub("  +", " ", t2.strip())
                    c_h1 += 1
            i += 1

        badth1 = False
        if c_title == 0:
            r.append("[☰FAIL☷] missing &lt;title> directive")
            badth1 = True
        if c_h1 == 0:
            r.append("[☰FAIL☷] missing &lt;h1> element")
            badth1 = True
        if c_title > 1:
            r.append("[☰FAIL☷] too many &lt;title> directives")
            badth1 = True
        if c_h1 > 1:
            r.append("[☰FAIL☷] too many &lt;h1> elements")
            badth1 = True

        if not badth1:
            # clean up title
            t3 = t1.strip()

            # clean up h1
            t4 = re.sub(r"<br.*?>", "#", t2)
            t4 = re.sub(r"<.*?>", "", t4)
            t4 = re.sub(r"\s+", " ", t4)
            t4 = re.sub(r"#", " ", t4)
            r.append("[info] title/h1 compare:")
            r.append("       title: {}".format(t3))
            r.append("          h1: {}".format(t4))

            if not t3.endswith(" | Project Gutenberg"):
                r.append("[☰warn☷] title should be of the form")
                r.append("          Alice's Adventures in Wonderland | Project Gutenberg")
        self.apl(r)

    def load_language_registry(self):
        """
        Load the IANA language subtag registry from a pre-built JSON file.
        Returns a dict mapping lowercase subtag -> list of description strings.
        """
        json_path = os.path.join(self.root, "language-subtag-registry.json")
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except OSError:
            return {}

    def lang_check(self):
        """
        Find the document's main language and all other languages used,
        look up their names in the IANA registry, and report.
        """
        r = []

        lang_map = self.load_language_registry()

        def lang_name(code):
            """
            Given a code (e.g. 'en') return language name (e.g. 'English').
            Some codes have multiple names; if so, join them with a comma.
            """
            primary = code.lower().split("-")[0]
            names = lang_map.get(primary, [])
            return ", ".join(names)

        # Find main document language from <html lang="...">
        main_lang = ""
        for line in self.wb:
            m = re.search(r'<html[^>]*\blang=["\']([^"\']+)["\']', line)
            if m:
                main_lang = m.group(1)
                break

        # Collect all lang attribute values in the document
        all_langs = set()
        for line in self.wb:
            found = re.findall(r'\blang=["\']([^"\']+)["\']', line)
            # Ignore if this is the <html> tag. We found that already,
            # and don't want to re-report the main document language.
            # However, if any elements are tagged with the main document
            # language, they will still end up on the secondary language
            # list that way.
            if re.search(r'<html', line):
                continue
            for lang in found:
                all_langs.add(lang)

        other_langs = sorted(all_langs)

        if main_lang:
            name = lang_name(main_lang)
            if name:
                r.append(f"[pass] document language: {main_lang} ({name})")
            else:
                r.append(f"[☰warn☷] document language: {main_lang} (☱unknown☷)")
        else:
            r.append("[☰FAIL☷] document language: none specified")
        if other_langs:
            r.append("[info] other languages:")
            for lang in other_langs:
                name = lang_name(lang)
                if name:
                    r.append(f"          {lang} ({name})")
                else:
                    r.append(f"          {lang} (☱unknown☷)")
        self.apl(r)

    def lang_report(self):
        """
        Report all elements with an explicit lang attribute, showing
        tag name, language code, and text content, sorted three ways.
        """
        # Collect (tag, lang, content) tuples for elements with explicit lang attrs.
        # Use wbuf (whole file) to handle multi-line elements.
        # Skip the <html> tag itself.
        items = []
        for m in re.finditer(
            r'<(?!html\b)(\w+)\b([^>]*?\blang=["\']([^"\']+)["\'][^>]*)>(.*?)</\1>',
            self.wbuf,
            flags=re.DOTALL,
        ):
            tag = m.group(1)
            lang = m.group(3)
            raw_content = m.group(4)
            # Strip inner HTML tags to get text only
            text = re.sub(r'<[^>]+>', '', raw_content)
            # Decode HTML entities
            text = unescape(text)
            # Normalize whitespace
            text = re.sub(r'\s+', ' ', text).strip()
            if text:
                items.append((tag, lang, text))

        # Deduplicate while preserving tuple structure
        items = sorted(set(items))

        r = [f"[info] lang attribute report\n       {len(items)} unique elements with 'lang' attribute"]
        if not items:
            self.apl(r)
            return

        # In verbose mode, report everything (can be lengthy)
        if self.verbose:
            # Determine column widths
            tag_w = max(len(tag) for tag, _, _ in items)
            lang_w = max(len(lang) for _, lang, _ in items)

            def fmt(tag, lang, text):
                return f"         {tag:<{tag_w}}  {lang:<{lang_w}}  {text}"

            # Sort 1: by tag, then language, then content (case-insensitive)
            r.append("")
            r.append("       sorted by tag, then language:")
            for tag, lang, text in sorted(
                items, key=lambda x: (x[0].lower(), x[1].lower(), x[2].lower())
            ):
                r.append(fmt(tag, lang, text))

            # Sort 2: by content (case-insensitive)
            r.append("")
            r.append("       sorted by content:")
            for tag, lang, text in sorted(
                items, key=lambda x: x[2].lower()
            ):
                r.append(fmt(tag, lang, text))

            # Sort 3: by language, then content (case-insensitive)
            r.append("")
            r.append("       sorted by language, then content:")
            for tag, lang, text in sorted(
                items, key=lambda x: (x[1].lower(), x[2].lower())
            ):
                r.append(fmt(tag, lang, text))

        # If not verbose, report only a count of tags using each language
        else:
            lang_counts = {}
            for tag, lang, text in sorted(
                items, key=lambda x: (x[1].lower(), x[2].lower())
            ):
                if lang in lang_counts:
                    lang_counts[lang] += 1
                else:
                    lang_counts[lang] = 1

            for lang in sorted(lang_counts):
                times_label = "times" if lang_counts[lang] > 1 else "time"
                r.append(f"         lang={lang} seen {lang_counts[lang]} {times_label}")

        self.apl(r)

    def headingOutline(self):
        """
        show document
        """
        wbuf2 = re.sub(r"&", "&amp;", self.wbuf)
        parser = MyHTMLParser()
        parser.feed(wbuf2)
        self.apl(parser.theoutline)

    def preTags(self):
        """
        no pre tags in HTML
        """
        r = ["[pass] no &lt;pre> tags"]
        count = 0
        for line in self.wb:
            if "<pre" in line:
                count += 1
        if count != 0:
            r[0] = re.sub("pass", "☰FAIL☷", r[0])
            r.append("       number of &lt;pre> tags (should be 0): {}".format(count))
        self.apl(r)

    def charsetCheck(self):
        """
        character set should be UTF-8
        """
        r = ["[info] charset check"]
        cline = ""
        for line in self.wb:
            if "charset" in line:
                cline = line
        if cline == "":
            r[0] = re.sub("pass", "☰FAIL☷", r[0])
            r.append("       no charset found")
        else:
            r.append("       claimed: " + (cline.replace("<", "&lt;")).strip())
        info = os.popen("file {}".format(self.srcfile)).read()
        info = info.split(":")[1].strip()
        r.append("       detected: " + info.strip())
        self.apl(r)

    def DTDcheck(self):
        """
        check for valid document type header
        must handle HTML4 or HTML5
        """
        r = ["[pass] Document Type Header"]

        isHTML4 = False
        isHTML5 = False

        # look for HTML4
        if "DTD" in self.wb[0]:
            isHTML4 = True
        # look for HTML5
        if "<!DOCTYPE html>" in self.wb[0]:
            isHTML5 = True

        if not isHTML4 and not isHTML5:
            r[0] = re.sub("pass", "☰FAIL☷", r[0])
            r.append("       Document Type Header not recognized")
            self.apl(r)  # report
            return

        # here if we are HTML4 with "DTD" or or HTML5 with "DOCTYPE"
        # additional processing before reporting

        if isHTML4:
            r[0] += " (file is HTML4)"
            # have the first line. if it's not a complete line, then
            # add the second with a '|'
            cline = self.wb[0]
            if not cline.endswith(">"):
                cline = cline + "|" + self.wb[1]

            # error if HTML version other than XHTML 1.0 Strict or 1.1
            # relies on the '|'
            if "XHTML 1.0 Strict" not in cline and "XHTML 1.1" not in cline:
                r[0] = re.sub("pass", "☰warn☷", r[0])
                r.append("       version should be XHTML 1.0 Strict or 1.1")
                t001 = re.sub(r"\s+", " ", cline)
                t001 = re.sub(r"<", "&lt;", t001)
                if "|" in t001:
                    t002 = t001.split("|")
                    r.append("         {}".format(t002[0].strip()))
                    r.append("         {}".format(t002[1].strip()))
                else:
                    r.append("         {}".format(t001.strip()))

        if isHTML5:
            r[0] += " (file is HTML5)"

        self.apl(r)

    def altTags(self):
        """
        all img tags get evaluated for alt behavior
        """
        r = ["[pass] image alt tag tests"]
        filename_lines = []
        alt_is_missing = 0
        alt_is_empty = 0
        alt_is_blank = 0
        alt_is_text = 0
        maxalttext = ""
        maxalttextlen = 0
        for (line, _), raw, attrs in self.image_alts.images:
            if "alt" not in attrs:
                alt_is_missing += 1
            elif not attrs["alt"]:
                alt_is_empty += 1
            elif attrs["alt"].isspace():
                alt_is_blank += 1
            else:
                alt_is_text += 1
                if re.search(r"\b[\w-]+\.(?:jpe?g|png|svg)\b(?!\.\w)", attrs["alt"], re.I):
                    filename_lines.append(line)
            # Keep the existing length check separate from the filename warning.
            for t in re.findall(r"alt\s*=\s*(['\"])([^\1]+)\1", raw):
                if len(t) > maxalttextlen:
                    maxalttextlen = len(t)
                    maxalttext = t
        if alt_is_missing > 0:
            r[0] = re.sub("pass", "☰FAIL☷", r[0])
            r.append("       some images have no alt tag")
        if alt_is_blank > 0:
            r[0] = re.sub("pass", "☰FAIL☷", r[0])
            r.append("       some images have non-empty blank alt tags")
        if filename_lines:
            r[0] = re.sub("pass", "☰warn☷", r[0])
            for line in filename_lines:
                r.append(f"       image filename in alt text on line {line}. Use a description instead.")
        if maxalttextlen >= 10:
            r[0] = re.sub("pass", "☰warn☷", r[0])
            r.append("       alt text too long ({} chars)".format(maxalttextlen))
            r.append("         {}".format(maxalttext))

        r.append("       {} images with missing alt tags".format(alt_is_missing))
        r.append("       {} images with empty alt tags".format(alt_is_empty))
        r.append("       {} images with blank alt tags".format(alt_is_blank))
        r.append("       {} images with textual alt tags".format(alt_is_text))
        r.append("       max alt text length: {}".format(maxalttextlen))
        self.apl(r)

    def ppvTests(self):
        """
        consolidated tests particular to DP PPV
        """
        self.ap("")
        t = "DP PPV tests"
        self.ap("----- {} ".format(t) + "-" * (73 - len(t)))

        self.h1Title()
        self.preTags()
        self.charsetCheck()
        self.DTDcheck()
        self.altTags()
        self.lang_check()
        self.lang_report()
        self.headingOutline()
        self.inlineStyles()

    # --------------------------------------------------------------------------------------

    def inlineStyles(self):
        """
        report all HTML tags that use the style attribute (inline styles)
        """
        r = []

        for i, line in enumerate(self.wb):
            for m in re.finditer(r'<(\w+)[^>]*\bstyle\s*=\s*(["\'])(.*?)\2', line):
                tag = m.group(1)
                style = m.group(3)
                r.append("         line {:>5}: &lt;{}&gt; {}".format(i + 1, tag, style))

        r.insert(0, "[info] inline styles found" if r else "[pass] no inline styles found")
        self.apl(r)

    # --------------------------------------------------------------------------------------

    def classchcount(self):
        """
        class chapter count and h2 count
        """
        r = ["[info] class chapter count and h2 count"]
        cchcount = 0
        h2count = 0
        for line in self.wb:
            n = re.findall(r"class=[\"']\bchapter\b[\"']", line)
            cchcount += len(n)
            n = re.findall(r"<h2", line)
            h2count += len(n)
        r.append("       {} class chapter, {} &lt;h2> tags".format(cchcount, h2count))
        self.apl(r)

    def pgTests(self):
        """
        consolidated tests particular to Project Gutenberg
        """
        self.ap("")
        t = "Project Gutenberg tests"
        self.ap("----- {} ".format(t) + "-" * (73 - len(t)))

        self.classchcount()

    # --------------------------------------------------------------------------------------

    def find_used_CSS(self):
        """
        CSS user has used in a class statement
        """
        for line in self.wb:
            m = re.findall(r"class=['\"](.*?)['\"]", line)
            if m:
                for mx in m:
                    mx2 = mx.split(" ")
                    for mx3 in mx2:
                        if mx3 != "":
                            self.usedcss[mx3] = 1

    def find_defined_CSS(self):
        """
        CSS user has defined is placed in udefcss map
        """
        t = [] # place to build a CSS block
        i = 0

        # advance to <style type="text/css"> or <style> line for HTML5
        while ( i < len(self.wb)
                and not re.search(r'style.*?type.*?text.*?css', self.wb[i])
                and not re.search(r'<style>', self.wb[i]) ):
            i += 1
        i += 1 # move into the CSS

        while i < len(self.wb) and "</style>" not in self.wb[i]:
            t.append(self.wb[i]) # append everything until the closing </style>
            i += 1

        # there may be a user's second CSS block (used by DPC, for one)
        # continue and look for another

        # advance to next <style type="text/css"> or <style> line for HTML5
        while ( i < len(self.wb)
          and not re.search(r'style.*?type.*?text.*?css', self.wb[i])
          and not re.search(r'<style>', self.wb[i]) ):
            i += 1
        i += 1

        while i < len(self.wb) and "</style>" not in self.wb[i]:
            t.append(self.wb[i])
            i += 1

        # strip out any comments in css
        i = 0
        while i < len(t):
            if t[i].strip().startswith("/*") and t[i].strip().endswith("*/"):
                del(t[i])
                continue
            if t[i].strip().startswith("/*"):
                del(t[i])
                while not t[i].strip().endswith("*/"):
                    del(t[i])
                del(t[i])
            i += 1

        # unwrap CSS
        i = 0
        while i < len(t):
            while i < len(t)-1 and t[i].count("{") != t[i].count("}"):
                t[i] = t[i] + " " + t[i + 1]
                del t[i + 1]
            if t[i].count("{") != t[i].count("}") :
                s = re.sub(r"\s+", " ", t[i])
                s = s.strip()
                if len(s) > 40:
                    s = s[0:40] + "..."
                self.fatal("runaway CSS block near: {}".format(s))
            t[i] = re.sub(r"\s+", " ", t[i])
            t[i] = t[i].strip()
            i += 1

        # remove @media bracketing
        for i, _ in enumerate(t):
            t[i] = t[i].strip()
            if "@media" in t[i]:
                t[i] = re.sub(r"@media.*?{", "", t[i])
                t[i] = re.sub(r"}$", "", t[i])
            t[i] = t[i].strip()

        # remove definitions
        # ".large { font-size: large; }" -> ".large"
        for i, _ in enumerate(t):
            t[i] = re.sub(r"{[^}]+}", "", t[i])
            t[i] = t[i].strip()

        # remove
        # div.linegroup > :first-child
        for i, _ in enumerate(t):
            t[i] = re.sub(r">.*", "", t[i])
            t[i] = t[i].strip()

        # remove
        # "hr.pb" -> ".pb"
        # div.poem.apdx -> ".poem.apdx" which will become ".poem .apdx" below
        for i, _ in enumerate(t):
            t[i] = re.sub(r"\p{L}+(\.\p{L}+)", r"\1", t[i])

        for s in t:
            s = s.replace(".", " .")  # ".poem.apdx" becomes " .poem .apdx"
            s = s.replace("  "," ")
            s = s.strip()
            s = s.replace(",", " ")  # splits h1,h2,h3 {}
            utmp = s.split(" ")  # splits .linegroup .group
            for u00 in utmp:
                # Keep the class name before a pseudo-class or pseudo-element.
                if u00.startswith("."):
                    self.udefcss[u00[1:].partition(":")[0]] = 1

    def resolve_CSS(self):
        """
        resolve CSS used and defined
        usedcss and udefcss
        """

        r = ["[info] CSS checks", "  defined CSS:"]

        # show all CSS
        s = ""
        for key in sorted(self.udefcss):
            s = s + " " + key
            if len(s) > 60:
                r.append("    " + s.strip())
                s = ""
        if s != "":
            r.append("   " + s)

        r.append("  used CSS:")
        s = ""
        for key in sorted(self.usedcss):
            s = s + " " + key
            if len(s) > 60:
                r.append("    " + s.strip())
                s = ""
        if s != "":
            r.append("   " + s)

        # CSS used in a class but not defined
        css_used_not_defined = False
        badk = {}
        for key in self.usedcss:
            if key not in self.udefcss and not str(key).startswith("x-ebookmaker"):
                badk[key] = 1
        if badk:
            css_used_not_defined = True
            s = ""
            r.append("  not defined but used:")
            for k in sorted(badk):
                s = s + " " + k
                if len(s) > 60:
                    r.append("    " + s.strip())
                    s = ""
            if s != "":
                r.append("   " + s)

        # CSS defined but not used in a class
        css_defined_not_used = False
        badk = []
        for key in self.udefcss:
            # exclude x-ebookmaker used in PG projects
            if key not in self.usedcss and not str(key).startswith("x-ebookmaker"):
                badk.append(key)
        if badk:
            css_defined_not_used = True
            s = ""
            r.append("  defined but not used:")
            for k in sorted(badk):
                s = s + " " + k
                if len(s) > 60:
                    r.append("    " + s.strip())
                    s = ""
            if s != "":
                r.append("   " + s)

        # adjust the message

        if css_used_not_defined or css_defined_not_used:
            r[0] = re.sub(r"info", "☰warn☷", r[0])
        if css_used_not_defined and css_defined_not_used:
            r[0] = r[0] + " (unused CSS, undefined CSS)"
        else:
            if css_used_not_defined:
                r[0] = r[0] + " (not defined but used)"
            if css_defined_not_used:
                r[0] = r[0] + " (defined but not used)"
        self.apl(r)

    def testCSS(self):
        """
        CSS tests
        """
        self.ap("")
        t = "CSS tests"
        self.ap("----- {} ".format(t) + "-" * (73 - len(t)))

        self.find_used_CSS()
        self.find_defined_CSS()
        self.resolve_CSS()

    # --------------------------------------------------------------------------------------

    def saveReport(self):
        """
        save report with same encoding as source file
        """
        # see if we have a qualified name or not
        base = os.path.basename(self.outfile)
        # if they're equal, user gave us an unqualified name (just a file name,
        # no path to it)
        if base == self.outfile:
            # construct path into source directory
            fn = os.path.join(
                os.path.dirname(os.path.realpath(self.srcfile)), self.outfile
            )
        else:
            fn = self.outfile

        f1 = open(fn, "w", encoding="{}".format(self.encoding))

        # if self.encoding == "UTF-8":
        #    f1.write("\ufeff")  # BOM if UTF-8

        hdr = [
            "<html>",
            "<head>",
            '<meta charset="utf-8">',
            '<meta name=viewport content="width=device-width, initial-scale=1">',
            "<title>pphtml report</title>",
            '<style type="text/css">',
            "body { margin-left: 1em;}",
            ".red { color:red; }",
            ".green { color:green; }",
            ".redonyel { color:red; background-color: #FFFFAA; }",
            ".greenonyel { color:green; background-color: #FFFFAA; }",
            ".silverfade { color:silver; }",
            ".black { color:black; }",
            ".dim { color:#999999; }",
            ".warn { color:brown; background-color:white; }",
            "td { padding-right:2em; }",
            "table { margin-left:2em; }",
            "</style>",
            "</head>",
            "<body>",
            "<pre>",
        ]

        for line in hdr:
            f1.write(line + "\r\n")

        f1.write("*" * 80 + "\r\n")
        f1.write("* {:<76} *\r\n".format("PPHTML RUN REPORT"))
        f1.write("* {:>76} *\r\n".format("started: " + self.NOW))
        f1.write("*" * 80 + "\r\n")

        f1.write("processing file: {}\r\n".format(os.path.basename(self.srcfile)))
        f1.write("pphtml version: {}\r\n".format(self.VERSION))

        # output test results
        for s in self.t:

            # there should not be any HTML tags in the report
            # if they are, put them in silver
            # s = s.replace("<", "<span class='silverfade'>&lt;")
            # s = s.replace(">", "&gt;</span>")

            s = s.replace("☴", "<span class='red'>")
            s = s.replace("☵", "<span class='green'>")
            s = s.replace("☰", "<span class='redonyel'>")
            s = s.replace("☱", "<span class='greenonyel'>")
            s = s.replace("☲", "<span class='dim'>")
            s = s.replace("☳", "<span class='black'>")
            s = s.replace("☶", "<span class='warn'>")
            s = s.replace("☷", "</span>")
            s = s.replace("❮", "<")
            s = s.replace("❯", ">")

            f1.write("{:s}\r\n".format(s))

        # footer
        f1.write("-" * 80 + "\r\n")
        f1.write("run complete")
        ftr = ["</pre>", "</body>", "</html>"]
        for line in ftr:
            f1.write(line)

        f1.close()

    def run(self):
        """
        run function sequence
        """

        self.loadFile()
        self.documentInfo()
        self.imageTests()
        self.linkTests()
        self.ppvTests()
        self.pgTests()
        self.testCSS()
        self.saveReport()

    def __str__(self):
        return "pphtml"


def parse_args():
    """
    parse user-supplied arguments
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("-i", "--infile", help="input file", required=True)
    parser.add_argument("-o", "--outfile", help="output file", required=True)
    parser.add_argument("-v", "--verbose", help="verbose", action="store_true")
    args = vars(parser.parse_args())
    return args


def main():
    """
    main entry point
    """
    args = parse_args()
    pphtml = Pphtml(args)
    pphtml.run()


if __name__ == "__main__":
    sys.exit(main())
