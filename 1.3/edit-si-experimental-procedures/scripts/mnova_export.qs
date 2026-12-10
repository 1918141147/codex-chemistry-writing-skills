// Read-only Mnova 14 publication-clean batch exporter & NMR.txt extractor
// CLI: MestReNova.exe -nogui -w mnova_export.qs -sf "batchSpectra,<request.txt>"
//
// In-memory operations ONLY (NEVER saves or modifies the source .mnova files):
//   1. Extracts 1H (multiplets/peaks, 2 decimals) and 13C (peaks, 1 decimal) into NMR_extracted.txt
//      BEFORE clearing visual multiplet boxes.
//   2. Hides top-left raw file title (title.visible = false).
//   3. Hides Y-axis ticks on 1D spectra ONLY (2D spectra keep F1 vertical ppm axis).
//   4. Standardizes 1D peak decimals: 1H -> 2 decimals, 13C -> 1 decimal.
//   5. Clears multiplet callout boxes & overlapping multiplet integrals on 1D spectra,
//      preserving standard peak picks, regular integrals, and structure insets.
//   6. Smart full-spectrum symmetric zoom:
//        - 1H: high-field = -0.2 ppm; low-field = ceil((maxPeak + 0.7) * 2) / 2 (at least 8.5 ppm)
//        - 13C: high-field = -2.0 ppm; low-field = ceil((maxPeak + 12) / 10) * 10
//        - 2D: restore full spectrum view
//   7. 13C vertical peak height normalization (~3/4 of plot height, avoiding solvent peak domination):
//        calls fitToHighestCompound() (fallback fitToHeight()) and scales vertical zoom to ~0.75.

function readFile(path) {
  var f = new File(path);
  f.open(File.ReadOnly);
  var t = new TextStream(f);
  t.codec = "UTF-8";
  var s = t.readAll();
  f.close();
  return s;
}

function writeFile(path, s) {
  var f = new File(path);
  f.open(File.WriteOnly);
  var t = new TextStream(f);
  t.codec = "UTF-8";
  t.write(s);
  f.close();
}

function fmtNum(val, dec) {
  var num = Number(val);
  if (isNaN(num)) return String(val);
  return num.toFixed(dec);
}

function normalizeSolventLabel(solv) {
  var s = String(solv || "").trim();
  if (!s) return "solvent";
  return s;
}

function extract1DTextLine(n) {
  var nuc = String(n.nucleus(1, false) || "").toUpperCase();
  var freq = Math.round(Number(n.frequency(1) || 0));
  var solv = normalizeSolventLabel(n.solvent || (n.solventName ? n.solventName() : ""));
  var is1H = nuc.indexOf("1H") >= 0;
  var is13C = nuc.indexOf("13C") >= 0;
  if (!is1H && !is13C) return "";

  if (is1H) {
    var parts = [];
    try {
      var mults = n.multiplets();
      if (mults && mults.count > 0) {
        var arr = [];
        for (var m = 0; m < mults.count; m++) {
          var ml = mults.at(m);
          arr.push(ml);
        }
        arr.sort(function(a, b) { return Number(b.delta) - Number(a.delta); });
        for (var i = 0; i < arr.length; i++) {
          var it = arr[i];
          var cat = String(it.category || "m");
          var nH = Math.round(Number(it.nH || 0));
          var jArr = [];
          try {
            var jl = it.jList ? it.jList() : null;
            if (jl) {
              var jCount = (jl.count !== undefined) ? jl.count : (jl.length || 0);
              var rawJ = [];
              for (var j = 0; j < jCount; j++) {
                var jVal = jl.at ? jl.at(j) : jl[j];
                if (jVal !== undefined && jVal !== null && !isNaN(Number(jVal))) {
                  rawJ.push(Number(jVal));
                }
              }
              rawJ.sort(function(a, b) { return b - a; });
              for (var rj = 0; rj < rawJ.length; rj++) jArr.push(fmtNum(rawJ[rj], 1));
            }
          } catch (ej) {}
          var detail = cat;
          if (jArr.length) detail += ", J = " + jArr.join(", ") + " Hz";
          if (nH > 0) detail += ", " + nH + "H";
          var shiftStr = (cat === "m" && it.rangeMax !== undefined && it.rangeMin !== undefined && Math.abs(it.rangeMax - it.rangeMin) > 0.03)
            ? (fmtNum(it.rangeMax, 2) + "–" + fmtNum(it.rangeMin, 2))
            : fmtNum(it.delta, 2);
          parts.push(shiftStr + " (" + detail + ")");
        }
      }
    } catch (em) {}

    // Fallback to raw peaks if no multiplets saved
    if (!parts.length) {
      try {
        var pks = n.peaks();
        var parr = [];
        for (var k = 0; k < pks.count; k++) {
          var pk = pks.at(k);
          // Skip solvent/impurity peak types if flagged (type 0 = compound)
          if (pk.type === undefined || pk.type === 0) parr.push(Number(pk.delta(1)));
        }
        parr.sort(function(a, b) { return b - a; });
        for (var q = 0; q < parr.length; q++) parts.push(fmtNum(parr[q], 2));
      } catch (ep) {}
    }
    if (!parts.length) return "";
    return "¹H NMR (" + freq + " MHz, " + solv + ") δ " + parts.join(", ") + ".";
  }

  if (is13C) {
    var cVals = [];
    try {
      var cpks = n.peaks();
      for (var c = 0; c < cpks.count; c++) {
        var cpk = cpks.at(c);
        if (cpk.type === undefined || cpk.type === 0) cVals.push(Number(cpk.delta(1)));
      }
      cVals.sort(function(a, b) { return b - a; });
    } catch (ec) {}
    if (!cVals.length) return "";
    var cStrs = [];
    for (var idx = 0; idx < cVals.length; idx++) cStrs.push(fmtNum(cVals[idx], 1));
    return "¹³C NMR (" + freq + " MHz, " + solv + ") δ " + cStrs.join(", ") + ".";
  }
  return "";
}

function getMaxCompoundPeak(n) {
  var maxP = null;
  try {
    var pks = n.peaks();
    for (var i = 0; i < pks.count; i++) {
      var pk = pks.at(i);
      // type 0 = compound peak; fall back to all peaks if none marked 0
      if (pk.type === 0) {
        var d = Number(pk.delta(1));
        if (maxP === null || d > maxP) maxP = d;
      }
    }
    if (maxP === null) {
      for (var j = 0; j < pks.count; j++) {
        var d2 = Number(pks.at(j).delta(1));
        if (maxP === null || d2 > maxP) maxP = d2;
      }
    }
  } catch (e) {}
  return maxP;
}

function isSolvent13CPeak(delta, solv) {
  var s = String(solv || "").toUpperCase();
  if (s.indexOf("CDCL3") >= 0 || s.indexOf("CHLOROFORM") >= 0) return (delta >= 76.0 && delta <= 78.3);
  if (s.indexOf("MEOD") >= 0 || s.indexOf("CD3OD") >= 0 || s.indexOf("METHANOL") >= 0) return (delta >= 47.5 && delta <= 50.5);
  if (s.indexOf("DMSO") >= 0) return (delta >= 38.5 && delta <= 40.6);
  if (s.indexOf("ACETONE") >= 0) return (delta >= 28.8 && delta <= 30.8) || (delta >= 205.0 && delta <= 207.5);
  return false;
}

function getMaxCompound13CIntensity(n) {
  var maxInt = 0;
  var solv = n.solvent || (n.solventName ? n.solventName() : "");
  try {
    var pks = n.peaks();
    for (var i = 0; i < pks.count; i++) {
      var pk = pks.at(i);
      var d = Number(pk.delta(1));
      var inten = Number(pk.intensity);
      if (pk.type === 0 && !isSolvent13CPeak(d, solv) && inten > maxInt) {
        maxInt = inten;
      }
    }
    if (maxInt <= 0) {
      for (var j = 0; j < pks.count; j++) {
        var pk2 = pks.at(j);
        var d2 = Number(pk2.delta(1));
        var inten2 = Number(pk2.intensity);
        if (!isSolvent13CPeak(d2, solv) && inten2 > maxInt) {
          maxInt = inten2;
        }
      }
    }
  } catch (e) {}
  return maxInt;
}

function compute1DRange(n) {
  var nuc = String(n.nucleus(1, false) || "").toUpperCase();
  var maxP = getMaxCompoundPeak(n);
  if (nuc.indexOf("1H") >= 0) {
    var hiH = 9.0;
    if (maxP !== null) {
      hiH = Math.ceil((maxP + 0.7) * 2.0) / 2.0;
      if (hiH < 8.5) hiH = 8.5;
    }
    return { kind: "1H", hi: hiH, lo: -0.2 };
  }
  if (nuc.indexOf("13C") >= 0) {
    var hiC = 180.0;
    if (maxP !== null) {
      hiC = Math.ceil((maxP + 12.0) / 10.0) * 10.0;
      if (hiC < 150.0) hiC = 150.0;
      if (hiC > 230.0) hiC = 230.0;
    }
    return { kind: "13C", hi: hiC, lo: -2.0 };
  }
  return null;
}

function applySmartZoomAndHeight(n, docRanges) {
  if (n.dimCount === 1) {
    var rng = compute1DRange(n);
    if (!rng) return;
    if (rng.kind === "1H") {
      try { n.horzZoom(rng.hi, rng.lo); } catch (e1) {
        try { n.zoom(rng.hi, rng.lo); } catch (e2) {}
      }
    } else if (rng.kind === "13C") {
      try { n.horzZoom(rng.hi, rng.lo); } catch (e3) {
        try { n.zoom(rng.hi, rng.lo); } catch (e4) {}
      }
      var maxCompInt = getMaxCompound13CIntensity(n);
      if (maxCompInt > 0) {
        var fromY = -maxCompInt * 0.08;
        var toY = maxCompInt / 0.72;
        try {
          n.vertZoom(fromY, toY);
        } catch (e5) {
          try { n.zoom(rng.hi, rng.lo, fromY, toY); } catch (e6) {}
        }
      }
    }
  } else if (n.dimCount === 2) {
    // Match 2D F2 (X, nuc2) and F1 (Y, nuc1) ranges directly to the compound's 1D 1H/13C ranges
    var nucY = String(n.nucleus(1, false) || "").toUpperCase();
    var nucX = String(n.nucleus(2, false) || "").toUpperCase();
    var full = null;
    try { full = n.getFullScaleLimits(); } catch (ef) {}

    var xLo = full ? full.fromX : -0.2;
    var xHi = full ? full.toX : 10.0;
    var yLo = full ? full.fromY : -0.2;
    var yHi = full ? full.toY : 10.0;

    if (nucX.indexOf("1H") >= 0 && docRanges && docRanges.h) {
      xLo = docRanges.h.lo; xHi = docRanges.h.hi;
    } else if (nucX.indexOf("13C") >= 0 && docRanges && docRanges.c) {
      xLo = docRanges.c.lo; xHi = docRanges.c.hi;
    }

    if (nucY.indexOf("1H") >= 0 && docRanges && docRanges.h) {
      yLo = docRanges.h.lo; yHi = docRanges.h.hi;
    } else if (nucY.indexOf("13C") >= 0 && docRanges && docRanges.c) {
      yLo = docRanges.c.lo; yHi = docRanges.c.hi;
    }

    try { n.horzZoom(xLo, xHi); } catch (ex1) {}
    try { n.vertZoom(yLo, yHi); } catch (ey1) {}
  }
}

function normalizeSpectrumForSI(n, docRanges) {
  try { n.setProperty("title.visible", false); } catch (e) {}
  var nuc = String(n.nucleus(1, false) || "").toUpperCase();
  if (n.dimCount === 1) {
    try { n.setProperty("axes.vertical.visible", false); } catch (e) {}
    if (nuc.indexOf("1H") >= 0) {
      try { n.setProperty("peaks.decimals", 2); } catch (e) {}
    } else if (nuc.indexOf("13C") >= 0) {
      try { n.setProperty("peaks.decimals", 1); } catch (e) {}
    }
    try {
      n.setMultiplets(new Multiplets());
    } catch (e1) {
      try { n.setProperty("multiplets.visible", false); } catch (e2) {}
    }
  }
  applySmartZoomAndHeight(n, docRanges);
  try { n.update(); } catch (e) {}
}

function batchSpectra(request) {
  var lines = readFile(request).replace(/\r/g, "").split("\n");
  var pdfOutDir = lines[0];
  var txtOutPath = lines[1];
  var metadata = [];
  var nmrBlocks = [];

  for (var k = 2; k < lines.length; k++) {
    if (!lines[k]) continue;
    var v = lines[k].split("|");
    var srcPath = v[0];
    var stem = v[1];
    var doc = null, locked = false;
    try {
      doc = new Document();
      Application.lockDocument(doc);
      locked = true;
      if (!serialization.open(srcPath, "mnpag")) throw Error("Cannot load source: " + srcPath);
      var pages = doc.pages();
      var compLines = [stem];

      // Pre-pass: determine compound's canonical 1D 1H and 13C ranges so all 2D spectra match them
      var docRanges = { h: null, c: null };
      for (var pi = 0; pi < pages.length; pi++) {
        var pSpecs = pages[pi].itemsByName("NMR Spectrum");
        for (var pj = 0; pj < pSpecs.length; pj++) {
          var pn = new NMRSpectrum(pSpecs[pj]);
          if (pn.dimCount === 1) {
            var r1 = compute1DRange(pn);
            if (r1 && r1.kind === "1H" && !docRanges.h) docRanges.h = r1;
            if (r1 && r1.kind === "13C" && !docRanges.c) docRanges.c = r1;
          }
        }
      }

      for (var i = 0; i < pages.length; i++) {
        var specs = pages[i].itemsByName("NMR Spectrum");
        if (!specs.length) {
          metadata.push([stem, i + 1, 0, "", "", String(pages[i].title || "").replace(/[\r\n]/g, " ")].join("\t"));
        }
        for (var j = 0; j < specs.length; j++) {
          var n = new NMRSpectrum(specs[j]);
          // 1. Extract NMR text BEFORE clearing multiplet objects
          if (n.dimCount === 1) {
            var lineTxt = extract1DTextLine(n);
            if (lineTxt) compLines.push(lineTxt);
          }
          // 2. Apply publication-clean formatting + matched 1D/2D zoom + 13C 3/4 height in memory
          normalizeSpectrumForSI(n, docRanges);
          metadata.push([
            stem, i + 1, n.dimCount, n.nucleus(1, false), n.experimentType,
            String(pages[i].title || "").replace(/[\r\n]/g, " "),
            n.getParam("Pulse Sequence"), n.specCount
          ].join("\t"));
        }
      }
      if (compLines.length > 1) nmrBlocks.push(compLines.join("\n"));
      serialization.save(pdfOutDir + "/" + stem + ".pdf", "pdf");
    } catch (e) {
      metadata.push([stem, "ERROR", String(e)].join("\t"));
    } finally {
      if (locked) Application.unlockDocument();
      if (doc) doc.destroy();
    }
    writeFile(pdfOutDir + "/inventory.tsv", metadata.join("\n"));
  }
  if (txtOutPath) {
    writeFile(txtOutPath, nmrBlocks.join("\n\n") + "\n");
  }
}
