// Read-only MestReNova 14 SI/Thesis publication-clean exporter & standard auditor
//
// Strictly READ-ONLY on source .mnova files:
//   - Always opens each source inside a fresh temporary Document()
//   - NEVER saves back over source .mnova; optional copy saved only to output_mnova
//   - NEVER calls spec.process(), re-picks peaks, re-integrates, or re-references
//     in preserve_processed mode (default true) — only audits against lab standards
//     and applies reversible in-memory display adjustments before export!
//
// CLI entry points:
//   1. JSON API (preferred): MestReNova.exe -nogui -w mnova_export.qs -sf "runExport,<req.json>"
//   2. Legacy TXT API      : MestReNova.exe -nogui -w mnova_export.qs -sf "batchSpectra,<req.txt>"

var SIExport = {};
SIExport.version = "2.0.0";

// =====================================================================
// Core Utilities
// =====================================================================
SIExport.text = function (v) {
    return (v === undefined || v === null) ? "" : String(v);
};

SIExport.num = function (v) {
    if (v === undefined || v === null || String(v).replace(/\s/g, "") === "") { return null; }
    var n = Number(v);
    return isFinite(n) ? n : null;
};

SIExport.safe = function (fn, warnings, label) {
    try {
        var val = fn();
        return val === undefined ? null : val;
    } catch (e) {
        if (warnings) { warnings.push(label + ": " + String(e)); }
        return null;
    }
};

SIExport.readUtf8 = function (path) {
    var f = new File(path), s;
    if (!f.open(File.ReadOnly)) { throw new Error("Cannot read file: " + path); }
    try {
        s = new TextStream(f);
        s.codec = "UTF-8";
        return s.readAll();
    } finally { f.close(); }
};

SIExport.writeUtf8 = function (path, content) {
    var f = new File(path), s;
    if (!f.open(File.WriteOnly)) { throw new Error("Cannot write file: " + path); }
    try {
        s = new TextStream(f);
        s.codec = "UTF-8";
        if (s.write(content) === false) { throw new Error("Write failed: " + path); }
        s.flush();
    } finally { f.close(); }
};

SIExport.fmtNum = function (val, dec) {
    var n = Number(val);
    if (!isFinite(n)) { return String(val); }
    return n.toFixed(dec);
};

SIExport.peakTypeName = function (type) {
    var names = ["Compound", "Solvent", "Impurity", "Artifact", "CS_Ref", "Quantification_Ref"], i;
    for (i = 0; i < names.length; i++) {
        if (typeof Peak !== "undefined" && typeof Peak[names[i]] !== "undefined" && type === Peak[names[i]]) {
            return names[i];
        }
    }
    return "Unknown(" + SIExport.text(type) + ")";
};

SIExport.listJ = function (m, reduced) {
    var list = new JList(m.jList(reduced)), vals = [], i;
    for (i = 0; i < list.length; i++) { vals.push(SIExport.num(list.at(i))); }
    return vals;
};

SIExport.displayFreq = function (nucleus, freq) {
    if (freq === null || freq <= 0) { return null; }
    if (String(nucleus).indexOf("13C") >= 0) { return Math.round(freq / 5) * 5; }
    return Math.round(freq);
};

SIExport.median = function (arr) {
    if (!arr || !arr.length) { return 0; }
    var copy = arr.slice(0);
    copy.sort(function (a, b) { return a - b; });
    var mid = Math.floor(copy.length / 2);
    return (copy.length % 2 === 1) ? copy[mid] : 0.5 * (copy[mid - 1] + copy[mid]);
};

SIExport.robustSigma = function (arr) {
    if (!arr || arr.length < 4) { return 0; }
    var med = SIExport.median(arr), absDev = [], i;
    for (i = 0; i < arr.length; i++) { absDev.push(Math.abs(arr[i] - med)); }
    var mad = SIExport.median(absDev);
    return mad * 1.4826;
};

SIExport.normSolventKey = function (solventName) {
    return SIExport.text(solventName).toLowerCase().replace(/[^a-z0-9]/g, "");
};

SIExport.solventRef = function (solventName, nucleus) {
    var s = SIExport.normSolventKey(solventName);
    var table = {
        "cdcl3":       { "1H": 7.26, "13C": 77.16 },
        "chloroformd": { "1H": 7.26, "13C": 77.16 },
        "chloroform":  { "1H": 7.26, "13C": 77.16 },
        "meod":        { "1H": 3.31, "13C": 49.00 },
        "cd3od":       { "1H": 3.31, "13C": 49.00 },
        "methanol":    { "1H": 3.31, "13C": 49.00 },
        "methanold4":  { "1H": 3.31, "13C": 49.00 },
        "dmso":        { "1H": 2.50, "13C": 39.52 },
        "dmsod6":      { "1H": 2.50, "13C": 39.52 },
        "acetone":     { "1H": 2.05, "13C": 29.84 },
        "acetoned6":   { "1H": 2.05, "13C": 29.84 },
        "cd3cn":       { "1H": 1.94, "13C": 1.32 },
        "mecn":        { "1H": 1.94, "13C": 1.32 },
        "acetonitriled3": { "1H": 1.94, "13C": 1.32 },
        "d2o":         { "1H": 4.79, "13C": null },
        "c6d6":        { "1H": 7.16, "13C": 128.06 },
        "benzened6":   { "1H": 7.16, "13C": 128.06 },
        "pyridine":    { "1H": 8.74, "13C": 150.35 },
        "pyridined5":  { "1H": 8.74, "13C": 150.35 }
    };
    if (table[s] && table[s][nucleus] !== undefined) {
        return table[s][nucleus];
    }
    return null;
};

SIExport.isSolvent13CPeak = function (delta, solv) {
    var s = SIExport.normSolventKey(solv);
    if (s.indexOf("cdcl3") >= 0 || s.indexOf("chloroform") >= 0) { return delta >= 76.55 && delta <= 77.75; }
    if (s.indexOf("meod") >= 0 || s.indexOf("cd3od") >= 0 || s.indexOf("methanol") >= 0) { return delta >= 47.5 && delta <= 50.5; }
    if (s.indexOf("dmso") >= 0) { return delta >= 38.5 && delta <= 40.6; }
    if (s.indexOf("acetone") >= 0) { return (delta >= 28.8 && delta <= 30.8) || (delta >= 205.0 && delta <= 207.5); }
    if (s.indexOf("cd3cn") >= 0 || s.indexOf("mecn") >= 0 || s.indexOf("acetonitrile") >= 0) {
        return (delta >= 0.3 && delta <= 2.3) || (delta >= 117.0 && delta <= 119.5);
    }
    if (s.indexOf("c6d6") >= 0 || s.indexOf("benzene") >= 0) { return delta >= 127.0 && delta <= 129.2; }
    if (s.indexOf("pyridine") >= 0) {
        return (delta >= 122.0 && delta <= 125.0) || (delta >= 134.0 && delta <= 137.0) || (delta >= 149.0 && delta <= 152.0);
    }
    return false;
};

SIExport.isDept1D = function (spec) {
    if (!spec || !spec.isValid() || spec.dimCount !== 1) { return false; }
    var et = SIExport.text(spec.experimentType).toUpperCase();
    var ps = SIExport.text(SIExport.safe(function () { return spec.getParam("Pulse Sequence"); }, [], "ps")).toUpperCase();
    var tt = SIExport.text(spec.title).toUpperCase();
    return (et.indexOf("DEPT") >= 0 || ps.indexOf("DEPT") >= 0 || tt.indexOf("DEPT") >= 0);
};

SIExport.classify2DTag = function (sp2) {
    var et = SIExport.text(sp2.experimentType).toUpperCase();
    var ps = SIExport.text(SIExport.safe(function () { return sp2.getParam("Pulse Sequence"); }, [], "ps")).toUpperCase();
    var tt = SIExport.text(sp2.title).toUpperCase();
    var blob = et + " " + ps + " " + tt;
    if (blob.indexOf("HSQC") >= 0 || blob.indexOf("HMQC") >= 0) { return "HSQC"; }
    if (blob.indexOf("HMBC") >= 0) { return "HMBC"; }
    if (blob.indexOf("NOESY") >= 0) { return "NOESY"; }
    if (blob.indexOf("ROESY") >= 0) { return "ROESY"; }
    if (blob.indexOf("TOCSY") >= 0) { return "TOCSY"; }
    if (blob.indexOf("COSY") >= 0) { return "COSY"; }
    return "2D";
};

// Multiplet-aware solvent center detector (read-only audit)
SIExport.detectSolventOffset = function (spec, nuc, solvName) {
    var ref = SIExport.solventRef(solvName, nuc);
    if (ref === null) { return null; }
    var n = SIExport.num(spec.count());
    var freq = SIExport.num(spec.frequency(1));
    var hz0 = SIExport.num(spec.hz());
    var sw = SIExport.num(spec.scaleWidth());
    if (!n || n < 32 || !freq || hz0 === null || sw === null) { return null; }

    var ppm0 = (hz0 + sw) / freq;
    var dPpm = (-sw / n) / freq;
    function ppmToIdx(p) {
        var idx = Math.round((p - ppm0) / dPpm);
        return Math.max(0, Math.min(n - 1, idx));
    }
    function idxToPpm(idx) { return ppm0 + idx * dPpm; }

    var bg = [], step = Math.max(1, Math.floor(n / 2048)), k;
    for (k = 0; k < n; k += step) { bg.push(spec.real(k)); }
    var bgMed = SIExport.median(bg);
    var sigma = SIExport.robustSigma(bg);

    var halfWin = (nuc === "13C") ? 3.0 : 0.09;
    var i1 = ppmToIdx(ref + halfWin), i2 = ppmToIdx(ref - halfWin);
    var a = Math.min(i1, i2), b = Math.max(i1, i2);
    var maxV = -1e30, maxIdx = a;
    for (k = a; k <= b; k++) {
        var v = spec.real(k) - bgMed;
        if (v > maxV) { maxV = v; maxIdx = k; }
    }
    if (nuc === "1H" && maxV < Math.max(8.0 * sigma, 1e-6)) {
        halfWin = 0.25;
        i1 = ppmToIdx(ref + halfWin); i2 = ppmToIdx(ref - halfWin);
        a = Math.min(i1, i2); b = Math.max(i1, i2);
        maxV = -1e30; maxIdx = a;
        for (k = a; k <= b; k++) {
            var vh = spec.real(k) - bgMed;
            if (vh > maxV) { maxV = vh; maxIdx = k; }
        }
    }
    if (maxV < Math.max(8.0 * sigma, 1e-6)) { return null; }

    var obsCenter = idxToPpm(maxIdx);
    if (nuc === "13C") {
        var minSepIdx = Math.max(2, Math.round(0.06 / Math.abs(dPpm)));
        var thresh = Math.max(8.0 * sigma, 0.08 * maxV);
        var peaksFound = [];
        for (k = a + 1; k < b; k++) {
            var vk = spec.real(k) - bgMed;
            if (vk >= thresh && vk >= (spec.real(k - 1) - bgMed) && vk >= (spec.real(k + 1) - bgMed)) {
                if (peaksFound.length && (k - peaksFound[peaksFound.length - 1].idx) < minSepIdx) {
                    if (vk > peaksFound[peaksFound.length - 1].val) {
                        peaksFound[peaksFound.length - 1] = { idx: k, val: vk, ppm: idxToPpm(k) };
                    }
                } else {
                    peaksFound.push({ idx: k, val: vk, ppm: idxToPpm(k) });
                }
            }
        }
        peaksFound.sort(function (x, y) { return x.ppm - y.ppm; });
        var jMinPpm = 14.0 / freq;
        var jMaxPpm = 38.0 / freq;
        var bestChain = null, bestScore = -1;
        for (var ci = 0; ci < peaksFound.length; ci++) {
            for (var cj = ci + 1; cj < peaksFound.length; cj++) {
                var gap = peaksFound[cj].ppm - peaksFound[ci].ppm;
                if (gap < jMinPpm) { continue; }
                if (gap > jMaxPpm) { break; }
                var chain = [peaksFound[ci], peaksFound[cj]];
                var expectedNext = peaksFound[cj].ppm + gap;
                for (var ck = cj + 1; ck < peaksFound.length; ck++) {
                    var diffNext = peaksFound[ck].ppm - expectedNext;
                    if (Math.abs(diffNext) <= 0.025) {
                        chain.push(peaksFound[ck]);
                        gap = (peaksFound[ck].ppm - peaksFound[ci].ppm) / (chain.length - 1);
                        expectedNext = peaksFound[ck].ppm + gap;
                    } else if (diffNext > 0.025) {
                        break;
                    }
                }
                if (chain.length >= 3) {
                    var sumV = 0;
                    for (var cm = 0; cm < chain.length; cm++) { sumV += chain[cm].val; }
                    var sc = sumV * (1.0 + 0.08 * chain.length);
                    if (sc > bestScore) { bestScore = sc; bestChain = chain; }
                }
            }
        }
        if (bestChain && bestChain.length >= 3) {
            var pArr = [];
            for (k = 0; k < bestChain.length; k++) { pArr.push(bestChain[k].ppm); }
            obsCenter = SIExport.median(pArr);
        } else {
            var fb1 = ppmToIdx(ref + 1.5), fb2 = ppmToIdx(ref - 1.5);
            var fa = Math.min(fb1, fb2), fb = Math.max(fb1, fb2);
            var fMax = -1e30, fIdx = fa;
            for (k = fa; k <= fb; k++) {
                var vf = spec.real(k) - bgMed;
                if (vf > fMax) { fMax = vf; fIdx = k; }
            }
            if (fMax >= Math.max(8.0 * sigma, 1e-6)) { obsCenter = idxToPpm(fIdx); }
        }
    }
    return {
        expected: ref,
        observed: Number(obsCenter.toFixed(4)),
        offset: Number((obsCenter - ref).toFixed(4))
    };
};

SIExport.isTmsCalibrated = function (spec, nuc) {
    var n = SIExport.num(spec.count());
    var freq = SIExport.num(spec.frequency(1));
    var hz0 = SIExport.num(spec.hz());
    var sw = SIExport.num(spec.scaleWidth());
    if (!n || n < 32 || !freq || hz0 === null || sw === null) { return false; }
    var ppm0 = (hz0 + sw) / freq;
    var dPpm = (-sw / n) / freq;
    function ppmToIdx(p) {
        var idx = Math.round((p - ppm0) / dPpm);
        return Math.max(0, Math.min(n - 1, idx));
    }
    function idxToPpm(idx) { return ppm0 + idx * dPpm; }
    var bg = [], step = Math.max(1, Math.floor(n / 2048)), k;
    for (k = 0; k < n; k += step) { bg.push(spec.real(k)); }
    var bgMed = SIExport.median(bg);
    var sigma = SIExport.robustSigma(bg);
    var halfWin = (nuc === "13C") ? 0.6 : 0.08;
    var okTol = (nuc === "13C") ? 0.025 : 0.005;
    var i1 = ppmToIdx(halfWin), i2 = ppmToIdx(-halfWin);
    var a = Math.min(i1, i2), b = Math.max(i1, i2);
    var maxV = -1e30, maxIdx = a;
    for (k = a; k <= b; k++) {
        var v = spec.real(k) - bgMed;
        if (v > maxV) { maxV = v; maxIdx = k; }
    }
    if (maxV < Math.max(15.0 * sigma, 1e-6)) { return false; }
    return Math.abs(idxToPpm(maxIdx)) <= okTol;
};

SIExport.measure13CStats = function (spec, solvName) {
    var n = SIExport.num(spec.count());
    var freq = SIExport.num(spec.frequency(1));
    var hz0 = SIExport.num(spec.hz());
    var sw = SIExport.num(spec.scaleWidth());
    if (!n || n < 64 || !freq || hz0 === null || sw === null) { return null; }
    var ppm0 = (hz0 + sw) / freq;
    var dPpm = (-sw / n) / freq;
    function ppmToIdx(p) {
        var idx = Math.round((p - ppm0) / dPpm);
        return Math.max(0, Math.min(n - 1, idx));
    }
    function idxToPpm(idx) { return ppm0 + idx * dPpm; }

    var bg = [], step = Math.max(1, Math.floor(n / 2048)), k;
    for (k = 0; k < n; k += step) {
        var pVal = idxToPpm(k);
        if (pVal < 2.0 || pVal > 215.0 || SIExport.isSolvent13CPeak(pVal, solvName)) { continue; }
        bg.push(spec.real(k));
    }
    if (bg.length < 32) {
        for (k = 0; k < n; k += step) { bg.push(spec.real(k)); }
    }
    var med = SIExport.median(bg);
    var sigma = SIExport.robustSigma(bg);

    function regMed(lo, hi) {
        var a = Math.min(ppmToIdx(hi), ppmToIdx(lo)), b = Math.max(ppmToIdx(hi), ppmToIdx(lo));
        if (b - a < 16) { return med; }
        var arr = [], st = Math.max(1, Math.floor((b - a) / 300)), j;
        for (j = a; j <= b; j += st) { arr.push(spec.real(j)); }
        return SIExport.median(arr);
    }
    var rMeds = [regMed(160, 190), regMed(115, 155), regMed(50, 70), regMed(5, 20)];
    var drift = Math.max.apply(null, rMeds) - Math.min.apply(null, rMeds);
    return { med: med, sigma: sigma, drift: drift };
};

SIExport.extractSaved1HMultiplets = function (spec) {
    var out = [], list, i, m, js;
    try {
        list = spec.multiplets();
        if (!list || !list.count) { return out; }
        for (i = 0; i < list.count; i++) {
            m = list.at(i);
            js = SIExport.safe(function () { return SIExport.listJ(m, true); }, [], "j_reduced") || [];
            out.push({
                name: SIExport.text(m.name),
                category: SIExport.text(m.category),
                delta: SIExport.num(m.delta),
                range_min: SIExport.num(m.rangeMin),
                range_max: SIExport.num(m.rangeMax),
                nH: SIExport.num(m.nH),
                j_hz: js
            });
        }
        out.sort(function (a, b) { return (b.delta || 0) - (a.delta || 0); });
    } catch (e) {}
    return out;
};

SIExport.classifyPeakGroup = function (pksInBox, freqHz, lo, hi, valH) {
    // Filter tiny noise shoulders (<5% of max intensity in box) and near-duplicate lines (<0.15 Hz)
    if (!pksInBox || !pksInBox.length) { return null; }
    var maxInt = 0, i;
    for (i = 0; i < pksInBox.length; i++) {
        if (pksInBox[i].inten > maxInt) { maxInt = pksInBox[i].inten; }
    }
    var kept = [];
    for (i = 0; i < pksInBox.length; i++) {
        if (maxInt <= 0 || pksInBox[i].inten >= 0.05 * maxInt) {
            kept.push(pksInBox[i]);
        }
    }
    if (!kept.length) { kept = pksInBox.slice(0); }
    kept.sort(function (a, b) { return a.delta - b.delta; });
    var merged = [];
    for (i = 0; i < kept.length; i++) {
        var cur = kept[i];
        if (merged.length && freqHz > 0 && Math.abs(cur.delta - merged[merged.length - 1].delta) * freqHz < 0.15) {
            if (cur.inten > merged[merged.length - 1].inten) {
                merged[merged.length - 1] = cur;
            }
        } else {
            merged.push(cur);
        }
    }

    var n = merged.length;
    var wSum = 0, intSum = 0;
    for (i = 0; i < n; i++) {
        var w = Math.max(merged[i].inten, 1e-9);
        wSum += merged[i].delta * w;
        intSum += w;
    }
    var center = (intSum > 0) ? (wSum / intSum) : (0.5 * (lo + hi));
    var nH = (valH !== null && isFinite(valH) && valH >= 0.4) ? Math.round(valH) : 0;
    var cat = "m", jHz = [], dReport = center;

    if (n === 1) {
        cat = "s";
        dReport = merged[0].delta;
    } else if (n === 2 && freqHz > 0) {
        var jD = (merged[1].delta - merged[0].delta) * freqHz;
        var rMin = Math.min(merged[0].inten, merged[1].inten);
        var rMax = Math.max(merged[0].inten, merged[1].inten);
        var ratio = (rMax > 0) ? (rMin / rMax) : 1.0;
        if (jD >= 0.8 && jD <= 19.0 && ratio >= 0.35) {
            cat = "d";
            jHz = [jD];
            dReport = 0.5 * (merged[0].delta + merged[1].delta);
        }
    } else if (n === 3 && freqHz > 0) {
        var j1 = (merged[1].delta - merged[0].delta) * freqHz;
        var j2 = (merged[2].delta - merged[1].delta) * freqHz;
        var avgT = 0.5 * (j1 + j2);
        var midH = merged[1].inten;
        var sideMax = Math.max(merged[0].inten, merged[2].inten);
        if (Math.abs(j1 - j2) <= 0.8 && avgT >= 1.0 && avgT <= 18.0 && midH >= 0.8 * sideMax) {
            cat = "t";
            jHz = [avgT];
            dReport = merged[1].delta;
        }
    } else if (n === 4 && freqHz > 0) {
        var g12 = (merged[1].delta - merged[0].delta) * freqHz;
        var g23 = (merged[2].delta - merged[1].delta) * freqHz;
        var g34 = (merged[3].delta - merged[2].delta) * freqHz;
        var g13 = g12 + g23;
        var g24 = g23 + g34;
        var avgQ = (g12 + g23 + g34) / 3.0;
        var innerMax = Math.max(merged[1].inten, merged[2].inten);
        var outerMin = Math.min(merged[0].inten, merged[3].inten);
        if (Math.abs(g12 - g23) <= 0.8 && Math.abs(g23 - g34) <= 0.8 && avgQ >= 3.0 && avgQ <= 12.0 && innerMax >= 1.2 * outerMin) {
            cat = "q";
            jHz = [avgQ];
            dReport = 0.25 * (merged[0].delta + merged[1].delta + merged[2].delta + merged[3].delta);
        } else {
            var jBig = 0.5 * (g13 + g24);
            var jSml = 0.5 * (g12 + g34);
            if (Math.abs(g12 - g34) <= 0.8 && Math.abs(g13 - g24) <= 0.8 && jSml >= 0.8 && jBig <= 19.5 && (jBig - jSml) >= 0.8) {
                cat = "dd";
                jHz = [jBig, jSml];
                dReport = 0.25 * (merged[0].delta + merged[1].delta + merged[2].delta + merged[3].delta);
            }
        }
    }
    // Enforce conservative whitelist: only s, br s, d, dd, t, q; everything else -> m
    var allowed = { "s": 1, "br s": 1, "d": 1, "dd": 1, "t": 1, "q": 1 };
    if (!allowed[cat]) {
        cat = "m";
        jHz = [];
    }
    return {
        source: "auto",
        category: cat,
        delta: dReport,
        range_min: lo,
        range_max: hi,
        nH: nH,
        nH_raw: (valH !== null && isFinite(valH)) ? Number(valH.toFixed(2)) : null,
        j_hz: jHz
    };
};

SIExport.buildAutoMultipletsFromIntegrals = function (spec, solvName) {
    var out = [];
    var pks = spec.peaks();
    var ints = spec.integrals();
    var freqHz = Number(spec.frequency(1)) || 0;
    var sRef = SIExport.solventRef(solvName, "1H");

    var compPeaks = [];
    if (pks && pks.count) {
        for (var i = 0; i < pks.count; i++) {
            var pk = new Peak(pks.at(i));
            if (SIExport.peakTypeName(pk.type) !== "Compound") { continue; }
            var d = Number(pk.delta(1));
            if (!isFinite(d)) { continue; }
            if (sRef !== null && Math.abs(d - sRef) <= 0.03) { continue; }
            if (Math.abs(d) <= 0.04) { continue; }
            compPeaks.push({ delta: d, inten: Number(pk.intensity) || 0 });
        }
    }
    if (!compPeaks.length) { return { mults: out, compPeaks: compPeaks, totalIntArea: 0 }; }

    var totalIntArea = 0;
    if (ints && ints.count > 0) {
        var nv = ints.normValue;
        for (var ii = 0; ii < ints.count; ii++) {
            var iv = new Integral(ints.at(ii));
            var lo = Math.min(iv.rangeMin(1), iv.rangeMax(1));
            var hi = Math.max(iv.rangeMin(1), iv.rangeMax(1));
            if (lo <= 0.05 && hi >= -0.05) { continue; }
            if (sRef !== null && lo <= sRef + 0.04 && hi >= sRef - 0.04) { continue; }
            var valH = Number(iv.integralValue(nv));
            if (!isFinite(valH) || valH < 0) { continue; }
            var pksInBox = [];
            for (var pi = 0; pi < compPeaks.length; pi++) {
                if (compPeaks[pi].delta >= lo - 0.003 && compPeaks[pi].delta <= hi + 0.003) {
                    pksInBox.push(compPeaks[pi]);
                }
            }
            if (!pksInBox.length) { continue; }
            totalIntArea += valH;
            var cls = SIExport.classifyPeakGroup(pksInBox, freqHz, lo, hi, valH);
            if (cls) { out.push(cls); }
        }
    } else {
        // Fallback cluster grouping if spectrum has peaks but ZERO integrals (nH=0)
        var sorted = compPeaks.slice(0).sort(function (a, b) { return b.delta - a.delta; });
        var grp = [sorted[0]];
        for (var gi = 1; gi < sorted.length; gi++) {
            if (Math.abs(sorted[gi - 1].delta - sorted[gi].delta) <= 0.045) {
                grp.push(sorted[gi]);
            } else {
                var glo = grp[grp.length - 1].delta - 0.01, ghi = grp[0].delta + 0.01;
                var c1 = SIExport.classifyPeakGroup(grp, freqHz, glo, ghi, 0);
                if (c1) { out.push(c1); }
                grp = [sorted[gi]];
            }
        }
        var glo2 = grp[grp.length - 1].delta - 0.01, ghi2 = grp[0].delta + 0.01;
        var c2 = SIExport.classifyPeakGroup(grp, freqHz, glo2, ghi2, 0);
        if (c2) { out.push(c2); }
    }
    out.sort(function (a, b) { return (b.delta || 0) - (a.delta || 0); });
    return { mults: out, compPeaks: compPeaks, totalIntArea: totalIntArea };
};

SIExport.rangesOverlap = function (a, b) {
    var aLo = (a.range_min !== null && a.range_max !== null) ? Math.min(a.range_min, a.range_max) : (a.delta - 0.02);
    var aHi = (a.range_min !== null && a.range_max !== null) ? Math.max(a.range_min, a.range_max) : (a.delta + 0.02);
    var bLo = (b.range_min !== null && b.range_max !== null) ? Math.min(b.range_min, b.range_max) : (b.delta - 0.02);
    var bHi = (b.range_min !== null && b.range_max !== null) ? Math.max(b.range_min, b.range_max) : (b.delta + 0.02);
    var ov = Math.min(aHi, bHi) - Math.max(aLo, bLo);
    if (ov > 0) {
        var minW = Math.max(Math.min(aHi - aLo, bHi - bLo), 1e-6);
        if (ov / minW >= 0.30) { return true; }
    }
    if (a.delta !== null && b.delta !== null && Math.abs(a.delta - b.delta) <= 0.03) {
        return true;
    }
    return false;
};

SIExport.formatMultipletList = function (mults, freqMhz, solvLabel) {
    var parts = [], i, it, cat, nH, jArr, j, detail, shiftStr;
    for (i = 0; i < mults.length; i++) {
        it = mults[i];
        cat = it.category || "m";
        nH = it.nH ? Math.round(it.nH) : 0;
        jArr = [];
        if (it.j_hz && it.j_hz.length) {
            var sortedJ = it.j_hz.slice(0).sort(function (a, b) { return b - a; });
            for (j = 0; j < sortedJ.length; j++) {
                if (sortedJ[j] !== null && isFinite(sortedJ[j])) { jArr.push(SIExport.fmtNum(sortedJ[j], 1)); }
            }
        }
        detail = cat;
        if (jArr.length) { detail += ", J = " + jArr.join(", ") + " Hz"; }
        if (nH > 0) { detail += ", " + nH + "H"; }
        shiftStr = (cat === "m" && it.range_max !== null && it.range_min !== null && Math.abs(it.range_max - it.range_min) > 0.03)
            ? (SIExport.fmtNum(it.range_max, 2) + "–" + SIExport.fmtNum(it.range_min, 2))
            : SIExport.fmtNum(it.delta, 2);
        parts.push(shiftStr + " (" + detail + ")");
    }
    if (!parts.length) { return ""; }
    return "¹H NMR (" + (freqMhz || "") + " MHz, " + (solvLabel || "solvent") + ") δ " + parts.join(", ") + ".";
};

SIExport.format1HTextLine = function (spec, freqMhz, solvLabel, autoMode) {
    var mode = autoMode || "off";
    var manual = SIExport.extractSaved1HMultiplets(spec);
    var meta = {
        multiplet_mode: "manual",
        manual_count: manual.length,
        auto_filled_count: 0,
        peak_coverage: null,
        integral_coverage: null,
        auto_filled_deltas: []
    };

    if (mode === "off") {
        if (manual.length) {
            meta.multiplet_mode = "manual_only";
            return { line: SIExport.formatMultipletList(manual, freqMhz, solvLabel), meta: meta };
        }
        var pks = spec.peaks(), parr = [], i;
        if (pks && pks.count) {
            for (i = 0; i < pks.count; i++) {
                var pk = new Peak(pks.at(i));
                if (SIExport.peakTypeName(pk.type) === "Compound") { parr.push(Number(pk.delta(1))); }
            }
            parr.sort(function (a, b) { return b - a; });
        }
        meta.multiplet_mode = "peaks_only";
        if (!parr.length) { return { line: "", meta: meta }; }
        var pStrs = [];
        for (i = 0; i < parr.length; i++) { pStrs.push(SIExport.fmtNum(parr[i], 2)); }
        return { line: "¹H NMR (" + (freqMhz || "") + " MHz, " + (solvLabel || "solvent") + ") δ " + pStrs.join(", ") + ".", meta: meta };
    }

    var built = SIExport.buildAutoMultipletsFromIntegrals(spec, solvLabel);
    var autoMults = built.mults;
    var compPeaks = built.compPeaks;

    if (mode === "force") {
        meta.multiplet_mode = "auto_forced";
        meta.manual_count = 0;
        meta.auto_filled_count = autoMults.length;
        for (var fi = 0; fi < autoMults.length; fi++) {
            meta.auto_filled_deltas.push(Number(autoMults[fi].delta.toFixed(2)));
        }
        return { line: SIExport.formatMultipletList(autoMults, freqMhz, solvLabel), meta: meta };
    }

    // mode === "auto": detect empty / partial / complete manual multiplets
    if (!manual.length) {
        meta.multiplet_mode = "auto_full";
        meta.auto_filled_count = autoMults.length;
        for (var ai = 0; ai < autoMults.length; ai++) {
            meta.auto_filled_deltas.push(Number(autoMults[ai].delta.toFixed(2)));
        }
        return { line: SIExport.formatMultipletList(autoMults, freqMhz, solvLabel), meta: meta };
    }

    // Measure coverage of manual multiplets against Compound peaks & Compound integral area
    var coveredPeaks = 0;
    for (var cp = 0; cp < compPeaks.length; cp++) {
        var dp = compPeaks[cp].delta;
        var hit = false;
        for (var mi = 0; mi < manual.length; mi++) {
            var mm = manual[mi];
            var loM = (mm.range_min !== null && mm.range_max !== null) ? Math.min(mm.range_min, mm.range_max) : (mm.delta - 0.03);
            var hiM = (mm.range_min !== null && mm.range_max !== null) ? Math.max(mm.range_min, mm.range_max) : (mm.delta + 0.03);
            if (dp >= loM - 0.01 && dp <= hiM + 0.01) { hit = true; break; }
        }
        if (hit) { coveredPeaks++; }
    }
    var peakCov = compPeaks.length > 0 ? (coveredPeaks / compPeaks.length) : 1.0;
    var manualArea = 0;
    for (var ma = 0; ma < manual.length; ma++) {
        if (manual[ma].nH && manual[ma].nH > 0) { manualArea += manual[ma].nH; }
    }
    var intCov = built.totalIntArea > 0 ? (manualArea / built.totalIntArea) : 1.0;
    meta.peak_coverage = Number(peakCov.toFixed(3));
    meta.integral_coverage = Number(intCov.toFixed(3));

    if (peakCov >= 0.80 && intCov >= 0.80) {
        meta.multiplet_mode = "manual_complete";
        return { line: SIExport.formatMultipletList(manual, freqMhz, solvLabel), meta: meta };
    }

    // Partial fill: preserve EVERY manual multiplet intact, append ONLY non-overlapping auto multiplets
    var merged = [];
    for (var m0 = 0; m0 < manual.length; m0++) {
        merged.push(manual[m0]);
    }
    for (var a0 = 0; a0 < autoMults.length; a0++) {
        var cand = autoMults[a0];
        var ovAny = false;
        for (var m1 = 0; m1 < manual.length; m1++) {
            if (SIExport.rangesOverlap(cand, manual[m1])) { ovAny = true; break; }
        }
        if (!ovAny) {
            merged.push(cand);
            meta.auto_filled_deltas.push(Number(cand.delta.toFixed(2)));
        }
    }
    merged.sort(function (a, b) { return (b.delta || 0) - (a.delta || 0); });
    meta.multiplet_mode = "partial_fill";
    meta.auto_filled_count = meta.auto_filled_deltas.length;
    return { line: SIExport.formatMultipletList(merged, freqMhz, solvLabel), meta: meta };
};

SIExport.format13CTextLine = function (spec, freqMhz, solvLabel) {
    var pks = spec.peaks(), cVals = [], i;
    if (pks && pks.count) {
        for (i = 0; i < pks.count; i++) {
            var pk = new Peak(pks.at(i));
            var d = Number(pk.delta(1));
            if (SIExport.peakTypeName(pk.type) === "Compound" && !SIExport.isSolvent13CPeak(d, solvLabel)) {
                cVals.push(d);
            }
        }
        cVals.sort(function (a, b) { return b - a; });
    }
    if (!cVals.length) { return ""; }
    var strs = [];
    for (i = 0; i < cVals.length; i++) { strs.push(SIExport.fmtNum(cVals[i], 1)); }
    return "¹³C NMR (" + (freqMhz || "") + " MHz, " + (solvLabel || "solvent") + ") δ " + strs.join(", ") + ".";
};

// Inspect a single page without mutating anything
SIExport.inspectPage = function (page, pageNum) {
    var items = page.itemsByName("NMR Spectrum");
    var info = {
        page: pageNum,
        item_count: items ? items.length : 0,
        has_1h: false,
        has_13c: false,
        has_dept: false,
        has_2d: false,
        dim_max: 0,
        primary_tag: "OTHER",
        solvents: [],
        freqs_1d: [],
        freq_f1: null,
        freq_f2: null,
        nuc_f1: "",
        nuc_f2: "",
        pulse_sequences: [],
        spec_count_max: 1,
        peak_count_total: 0,
        integral_count_total: 0,
        multiplet_count_total: 0
    };
    if (!items || !items.length) { return info; }

    var seenSolv = {};
    for (var j = 0; j < items.length; j++) {
        var sp = new NMRSpectrum(items[j]);
        if (!sp.isValid()) { continue; }
        var sc = SIExport.num(sp.specCount) || 1;
        if (sc > info.spec_count_max) { info.spec_count_max = sc; }
        var origIdx = sp.curSpecIndex;
        for (var k = 0; k < sc; k++) {
            if (sc > 1) { try { sp.curSpecIndex = k; } catch (esci) {} }
            var dim = sp.dimCount;
            if (dim > info.dim_max) { info.dim_max = dim; }
            var solv = SIExport.text(sp.solventName(false)).trim();
            if (solv && !seenSolv[solv]) { seenSolv[solv] = true; info.solvents.push(solv); }
            var ps = SIExport.text(SIExport.safe(function () { return sp.getParam("Pulse Sequence"); }, [], "ps")).trim();
            if (ps) { info.pulse_sequences.push(ps); }
            if (dim === 1) {
                var nuc = SIExport.text(sp.nucleus(1, false));
                var fmhz = SIExport.displayFreq(nuc, SIExport.num(sp.frequency(1)));
                var isD = SIExport.isDept1D(sp);
                if (isD) { info.has_dept = true; }
                else if (nuc === "1H") { info.has_1h = true; }
                else if (nuc === "13C") { info.has_13c = true; }
                info.freqs_1d.push({ nuc: nuc, is_dept: isD, mhz: fmhz, ps: ps });
                var pks = sp.peaks(), ints = sp.integrals(), mults = sp.multiplets();
                if (pks && pks.count) { info.peak_count_total += pks.count; }
                if (ints && ints.count) { info.integral_count_total += ints.count; }
                if (mults && mults.count) { info.multiplet_count_total += mults.count; }
            } else if (dim >= 2) {
                info.has_2d = true;
                info.primary_tag = SIExport.classify2DTag(sp);
                info.nuc_f1 = SIExport.text(sp.nucleus(1, false));
                info.nuc_f2 = SIExport.text(sp.nucleus(2, false));
                info.freq_f1 = SIExport.displayFreq(info.nuc_f1, SIExport.num(sp.frequency(1)));
                info.freq_f2 = SIExport.displayFreq(info.nuc_f2, SIExport.num(sp.frequency(2)));
                var pks2 = sp.peaks();
                if (pks2 && pks2.count) { info.peak_count_total += pks2.count; }
            }
        }
        if (sc > 1 && origIdx !== null && origIdx !== undefined) {
            try { sp.curSpecIndex = origIdx; } catch (er) {}
        }
    }

    if (!info.has_2d) {
        if (info.has_13c && info.has_dept) { info.primary_tag = "13C_BB_DEPT"; }
        else if (info.has_dept && !info.has_13c && !info.has_1h) { info.primary_tag = "DEPT"; }
        else if (info.has_13c) { info.primary_tag = "13C"; }
        else if (info.has_1h) { info.primary_tag = "1H"; }
    }
    return info;
};

// Filter grey non-compound peaks visually in memory (keeps Compound & Solvent)
SIExport.filterGreyPeaksInMemory = function (spec) {
    var pks = spec.peaks();
    if (!pks || !pks.count) { return { kept: 0, dropped: 0, types: {} }; }
    var keptList = new Peaks();
    var kept = 0, dropped = 0, types = {};
    for (var i = 0; i < pks.count; i++) {
        var pk = new Peak(pks.at(i));
        var pt = SIExport.peakTypeName(pk.type);
        types[pt] = (types[pt] || 0) + 1;
        if (pt === "Compound" || pt === "Solvent") {
            keptList.append(pk);
            kept++;
        } else {
            dropped++;
        }
    }
    if (dropped > 0) {
        try { spec.setPeaks(keptList); } catch (e) {}
    }
    return { kept: kept, dropped: dropped, types: types };
};

SIExport.countPeakTypes = function (spec) {
    var pks = spec.peaks(), types = {};
    if (!pks || !pks.count) { return types; }
    for (var i = 0; i < pks.count; i++) {
        var pk = new Peak(pks.at(i));
        var pt = SIExport.peakTypeName(pk.type);
        types[pt] = (types[pt] || 0) + 1;
    }
    return types;
};

SIExport.isWater1HPeak = function (delta, solv) {
    var s = SIExport.normSolventKey(solv);
    if (s.indexOf("cdcl3") >= 0 || s.indexOf("chloroform") >= 0) { return Math.abs(delta - 1.56) <= 0.08; }
    if (s.indexOf("dmso") >= 0) { return Math.abs(delta - 3.33) <= 0.12; }
    if (s.indexOf("meod") >= 0 || s.indexOf("cd3od") >= 0 || s.indexOf("methanol") >= 0) { return Math.abs(delta - 4.87) <= 0.15; }
    if (s.indexOf("acetone") >= 0) { return Math.abs(delta - 2.84) <= 0.10; }
    if (s.indexOf("cd3cn") >= 0 || s.indexOf("mecn") >= 0 || s.indexOf("acetonitrile") >= 0) { return Math.abs(delta - 2.13) <= 0.10; }
    if (s.indexOf("d2o") >= 0) { return Math.abs(delta - 4.79) <= 0.15; }
    return false;
};

SIExport.isSolvent1HPeak = function (delta, solv) {
    var s = SIExport.normSolventKey(solv);
    if (s.indexOf("pyridine") >= 0) {
        return Math.abs(delta - 8.74) <= 0.08 || Math.abs(delta - 7.58) <= 0.08 || Math.abs(delta - 7.22) <= 0.08;
    }
    var ref = SIExport.solventRef(solv, "1H");
    return (ref !== null) && (Math.abs(delta - ref) <= 0.08);
};

// Measure max shift & max non-solvent/non-water/non-TMS compound peak intensity safely
SIExport.measureCompoundPeaks = function (spec, nuc, solvName) {
    var pks = spec.peaks();
    var shifts = [], maxInt = 0, maxIntFallback = 0;
    if (pks && pks.count) {
        for (var i = 0; i < pks.count; i++) {
            var pk = new Peak(pks.at(i));
            var pt = SIExport.peakTypeName(pk.type);
            if (pt === "Compound") {
                var d = Number(pk.delta(1));
                var inten = Number(pk.intensity);
                shifts.push(d);
                if (nuc === "13C" && !SIExport.isSolvent13CPeak(d, solvName) && d > 2.0 && inten > maxInt) {
                    maxInt = inten;
                } else if (nuc === "1H") {
                    if (d > 0.2 && inten > maxIntFallback) { maxIntFallback = inten; }
                    if (d > 0.2 && !SIExport.isSolvent1HPeak(d, solvName) && !SIExport.isWater1HPeak(d, solvName) && inten > maxInt) {
                        maxInt = inten;
                    }
                }
            }
        }
    }
    if (nuc === "1H" && maxInt <= 0 && maxIntFallback > 0) {
        maxInt = maxIntFallback;
    }
    return { shifts: shifts, maxInt: maxInt };
};

SIExport.exportOneFile = function (entry, opts) {
    var srcPath = entry.source_path;
    var stem = entry.stem;
    var doc = null, locked = false;
    var t0 = (new Date()).getTime();
    try {
        doc = new Document();
        Application.lockDocument(doc);
        locked = true;
        if (!serialization.open(srcPath, "mnpag")) {
            throw new Error("Cannot open source .mnova: " + srcPath);
        }

        var includeDept = Boolean(opts.include_dept);
        var keepDuplicates = Boolean(opts.keep_duplicates);
        var hideTitle = (opts.hide_title !== undefined) ? Boolean(opts.hide_title) : true;
        var hide1DYAxis = (opts.hide_1d_yaxis !== undefined) ? Boolean(opts.hide_1d_yaxis) : true;
        var dropImpurities = (opts.drop_impurities !== undefined) ? Boolean(opts.drop_impurities) : true;
        var showMultiplets = Boolean(opts.show_multiplets);
        var autoMultipletsMode = SIExport.text(opts.auto_multiplets || "off");
        var linkTraces = Boolean(opts.link_traces);
        var include2D = (opts.include_2d !== undefined) ? Boolean(opts.include_2d) : true;
        var range1H = opts.range_1h || null;
        var range13C = opts.range_13c || null;

        // Pass 0: Inspect original pages BEFORE removing any DEPT/duplicate pages for audit trail
        var initPages = doc.pages();
        var origPageCount = initPages.length;
        var hasBbDeptPage = false;
        var hasStandalone13C = false;
        var initInfos = [];
        for (var ip = 0; ip < initPages.length; ip++) {
            var ii = SIExport.inspectPage(initPages[ip], ip + 1);
            initInfos.push(ii);
            if (ii.primary_tag === "13C_BB_DEPT") { hasBbDeptPage = true; }
            if (ii.primary_tag === "13C") { hasStandalone13C = true; }
        }

        var warnings = [];
        var removedPages = [];

        // Remove DEPT-only (or redundant stacked DEPT when clean standalone 13C exists) ONLY if include_dept === false (jmc_en)
        if (!includeDept) {
            var delDept = [];
            for (var dp = 0; dp < initPages.length; dp++) {
                var fi = initInfos[dp];
                if (fi.primary_tag === "DEPT" || (fi.primary_tag === "13C_BB_DEPT" && hasStandalone13C)) {
                    delDept.push(initPages[dp]);
                    removedPages.push({ orig_page: fi.page, reason: "dept_excluded_by_profile", tag: fi.primary_tag });
                }
            }
            if (delDept.length) {
                try { doc.deletePages(delDept); } catch (eDel) { warnings.push("delete_dept_pages: " + String(eDel)); }
            }
        } else if (hasBbDeptPage) {
            // In thesis_zh, keep BB+DEPT stacked pages untouched; pure DEPT-only page stays audited (manifest picks BB+DEPT)
        }

        // Deduplicate exact duplicate 1D/2D pages only when keep_duplicates === false
        if (!keepDuplicates) {
            var candPages = doc.pages();
            var dupGroups = {};
            for (var qp = 0; qp < candPages.length; qp++) {
                var qInfo = SIExport.inspectPage(candPages[qp], qp + 1);
                if (qInfo.item_count !== 1 || qInfo.spec_count_max > 1) { continue; }
                var qKey = null, qScore = -qp * 0.01;
                if (qInfo.primary_tag === "1H" || qInfo.primary_tag === "13C") {
                    var qF = qInfo.freqs_1d.length ? qInfo.freqs_1d[0].mhz : 0;
                    var qS = qInfo.solvents.length ? SIExport.normSolventKey(qInfo.solvents[0]) : "";
                    var qP = qInfo.pulse_sequences.length ? qInfo.pulse_sequences[0].toLowerCase() : "";
                    qKey = "1D|" + qInfo.primary_tag + "|" + qF + "|" + qS + "|" + qP;
                    qScore += (qInfo.multiplet_count_total > 0 ? 100 : 0) + Math.min(qInfo.peak_count_total, 50) + (qInfo.integral_count_total > 0 ? 10 : 0);
                } else if (qInfo.has_2d) {
                    var qP2 = qInfo.pulse_sequences.length ? qInfo.pulse_sequences[0].toLowerCase() : "";
                    qKey = "2D|" + qInfo.primary_tag + "|" + qInfo.nuc_f1 + "|" + qInfo.nuc_f2 + "|" + qP2;
                    qScore += Math.min(qInfo.peak_count_total, 50);
                }
                if (qKey) {
                    if (!dupGroups[qKey]) { dupGroups[qKey] = []; }
                    dupGroups[qKey].push({ page: candPages[qp], info: qInfo, score: qScore });
                }
            }
            var delDup = [];
            for (var dk in dupGroups) {
                if (!dupGroups.hasOwnProperty(dk)) { continue; }
                var grp = dupGroups[dk];
                if (grp.length <= 1) { continue; }
                grp.sort(function (a, b) { return b.score - a.score; });
                for (var gi = 1; gi < grp.length; gi++) {
                    delDup.push(grp[gi].page);
                    removedPages.push({ orig_page: grp[gi].info.page, reason: "duplicate_page", tag: grp[gi].info.primary_tag });
                }
            }
            if (delDup.length) {
                try { doc.deletePages(delDup); } catch (eDup) { warnings.push("delete_dup_pages: " + String(eDup)); }
            }
        }

        // Pass 1: Audit + compute canonical docRanges from 1D 1H and non-DEPT 13C (in memory, NO spec.process()!)
        var pages = doc.pages();
        var docRanges = { h: null, c: null };
        var clean1HSpec = null, clean13CSpec = null;
        var nmrTextLines = [];
        var pageRecords = [];
        var freqs1DSeen = {};

        for (var p = 0; p < pages.length; p++) {
            var pInfo = SIExport.inspectPage(pages[p], p + 1);
            var items = pages[p].itemsByName("NMR Spectrum");
            if (!items || !items.length) {
                pageRecords.push({
                    idx: p, page: p + 1, dim: 0, tag: "NON_NMR",
                    title: SIExport.text(pages[p].title).replace(/[\r\n]/g, " "),
                    solv: "", freqs_1d: [], freq_f1: null, freq_f2: null,
                    pulse_sequences: [], checks: [], warnings: []
                });
                continue;
            }
            if (pInfo.has_2d) { continue; } // styled in Pass 2

            var isStackedPage = (pInfo.primary_tag === "13C_BB_DEPT") || (pInfo.item_count >= 2) || (pInfo.spec_count_max > 1);
            var rec = {
                idx: p,
                page: p + 1,
                dim: 1,
                tag: pInfo.primary_tag,
                item_count: pInfo.item_count,
                spec_count_max: pInfo.spec_count_max,
                is_stacked: isStackedPage,
                title: SIExport.text(pages[p].title).replace(/[\r\n]/g, " "),
                solv: pInfo.solvents.length ? pInfo.solvents[0] : "",
                freqs_1d: pInfo.freqs_1d,
                freq_f1: pInfo.freqs_1d.length ? pInfo.freqs_1d[0].mhz : null,
                freq_f2: null,
                pulse_sequences: pInfo.pulse_sequences,
                peak_types_before: {},
                dropped_grey_ticks: 0,
                integral_count: 0,
                integral_sum_h: null,
                multiplet_count: 0,
                cal_status: "unknown",
                cal_offset_ppm: null,
                tms_calibrated: false,
                c13_snr_max: null,
                c13_drift_sigma_ratio: null,
                zoom_x: null,
                checks: [],
                warnings: []
            };

            for (var j = 0; j < items.length; j++) {
                var sp = new NMRSpectrum(items[j]);
                if (!sp.isValid() || sp.dimCount !== 1) { continue; }
                var sc = SIExport.num(sp.specCount) || 1;
                var nuc = SIExport.text(sp.nucleus(1, false));
                var solvName = SIExport.text(sp.solventName(false)).trim() || rec.solv;
                var fmhz = SIExport.displayFreq(nuc, SIExport.num(sp.frequency(1)));
                var isDept = SIExport.isDept1D(sp);
                if (nuc === "1H" || nuc === "13C") {
                    freqs1DSeen[nuc + "_" + (isDept ? "DEPT" : "STD")] = fmhz;
                }

                // Single-spectrum standard audit (BEFORE any visual grey-tick hiding)
                if (sc === 1 && !isDept && (nuc === "1H" || nuc === "13C")) {
                    var ptBefore = SIExport.countPeakTypes(sp);
                    for (var pkK in ptBefore) {
                        if (ptBefore.hasOwnProperty(pkK)) {
                            rec.peak_types_before[pkK] = (rec.peak_types_before[pkK] || 0) + ptBefore[pkK];
                        }
                    }
                    var refTol = (nuc === "13C") ? 0.08 : 0.012;
                    var solvChk = SIExport.detectSolventOffset(sp, nuc, solvName);
                    var tmsOk = SIExport.isTmsCalibrated(sp, nuc);
                    rec.tms_calibrated = tmsOk;
                    if (solvChk) {
                        rec.cal_offset_ppm = solvChk.offset;
                        if (Math.abs(solvChk.offset) <= refTol) {
                            rec.cal_status = "solvent_calibrated_ok";
                        } else if (tmsOk) {
                            rec.cal_status = "tms_calibrated_ok";
                        } else {
                            rec.cal_status = "offset_warn";
                            rec.warnings.push(nuc + " solvent " + solvName + " offset " + solvChk.offset + " ppm (expected " + solvChk.expected + ", observed " + solvChk.observed + ")");
                        }
                    } else if (tmsOk) {
                        rec.cal_status = "tms_calibrated_ok";
                    } else {
                        rec.cal_status = "solvent_not_detected";
                        if (nuc === "13C") {
                            // 13C solvent peak may simply be absent or unreferenced; keep gentle note
                            rec.checks.push("13C residual solvent peak not detected inside ±3 ppm window.");
                        }
                    }

                    if (nuc === "1H") {
                        var ints = sp.integrals();
                        var mults = sp.multiplets();
                        rec.integral_count = ints ? ints.count : 0;
                        rec.multiplet_count = mults ? mults.count : 0;
                        if (ints && ints.count > 0) {
                            var nv = ints.normValue;
                            var sumH = 0;
                            var sRef = SIExport.solventRef(solvName, "1H");
                            for (var ii1 = 0; ii1 < ints.count; ii1++) {
                                var iv1 = new Integral(ints.at(ii1));
                                var lo1 = Math.min(iv1.rangeMin(1), iv1.rangeMax(1));
                                var hi1 = Math.max(iv1.rangeMin(1), iv1.rangeMax(1));
                                if (lo1 <= 0.05 && hi1 >= -0.05) { continue; }
                                if (sRef !== null && lo1 <= sRef + 0.04 && hi1 >= sRef - 0.04) { continue; }
                                sumH += iv1.integralValue(nv);
                            }
                            rec.integral_sum_h = Number(sumH.toFixed(2));
                        } else {
                            rec.warnings.push("1H has no saved integrals.");
                        }
                        if (!sp.peaks() || sp.peaks().count === 0) {
                            rec.warnings.push("1H has no saved peaks.");
                        }
                        // Extract NMR text BEFORE hiding multiplet visual flags
                        var hRes = SIExport.format1HTextLine(sp, fmhz, solvName, autoMultipletsMode);
                        rec.multiplet_mode = hRes.meta.multiplet_mode;
                        rec.manual_multiplet_count = hRes.meta.manual_count;
                        rec.auto_filled_multiplet_count = hRes.meta.auto_filled_count;
                        rec.multiplet_peak_coverage = hRes.meta.peak_coverage;
                        rec.multiplet_integral_coverage = hRes.meta.integral_coverage;
                        if (hRes.meta.auto_filled_deltas && hRes.meta.auto_filled_deltas.length) {
                            rec.auto_filled_deltas = hRes.meta.auto_filled_deltas;
                        }
                        if (hRes.meta.multiplet_mode === "partial_fill") {
                            rec.checks.push("Partial manual multiplets preserved (" + hRes.meta.manual_count + "); auto-filled " + hRes.meta.auto_filled_count + " uncovered integral region(s) with conservative {s, d, dd, t, q -> m} classifier.");
                        } else if (hRes.meta.multiplet_mode === "auto_full" || hRes.meta.multiplet_mode === "auto_forced") {
                            rec.checks.push("Auto-generated " + hRes.meta.auto_filled_count + " multiplet(s) in memory from integrals/peaks ({s, d, dd, t, q -> m}); source .mnova untouched.");
                        }
                        if (hRes.line) { nmrTextLines.push(hRes.line); }
                    } else if (nuc === "13C") {
                        var cStats = SIExport.measure13CStats(sp, solvName);
                        var measPre = SIExport.measureCompoundPeaks(sp, "13C", solvName);
                        if (cStats && cStats.sigma > 0) {
                            var driftRatio = cStats.drift / cStats.sigma;
                            rec.c13_drift_sigma_ratio = Number(driftRatio.toFixed(2));
                            if (driftRatio > 0.40) {
                                rec.warnings.push("13C baseline drift " + driftRatio.toFixed(2) + "σ (> 0.40σ threshold); consider checking baseline in Mnova.");
                            }
                            if (measPre.maxInt > 0) {
                                rec.c13_snr_max = Number(((measPre.maxInt - cStats.med) / cStats.sigma).toFixed(1));
                            }
                        }
                        if (!sp.peaks() || sp.peaks().count === 0) {
                            rec.warnings.push("13C has no saved peaks.");
                        }
                        // Extract NMR text only once per compound from first BB 13C with peaks
                        if (nmrTextLines.join("\n").indexOf("¹³C NMR (") < 0) {
                            var cLine = SIExport.format13CTextLine(sp, fmhz, solvName);
                            if (cLine) { nmrTextLines.push(cLine); }
                        }
                    }

                    // Visual grey-tick hiding in memory only (when enabled)
                    if (dropImpurities) {
                        var fg = SIExport.filterGreyPeaksInMemory(sp);
                        rec.dropped_grey_ticks += fg.dropped;
                        if (fg.dropped > 0) {
                            rec.checks.push("Hidden " + fg.dropped + " grey non-compound tick(s) in exported image only.");
                        }
                    }
                }

                // Publication-clean display flags (in memory, NEVER modifies saved data)
                if (hideTitle) { try { sp.setProperty("title.visible", false); } catch (et) {} }
                if (hide1DYAxis) { try { sp.setProperty("axes.vertical.visible", false); } catch (ey) {} }
                try { sp.setProperty("peaks.decimals", nuc === "13C" ? 1 : 2); } catch (edp) {}
                try { sp.setProperty("peaks.show", true); } catch (e1) {}
                try { sp.setProperty("integrals.show", nuc === "1H" && !isDept); } catch (e2) {}
                try { sp.setProperty("multiplets.show", showMultiplets); } catch (e3) {}
                try { sp.setProperty("multiplets.integral.curve.show", showMultiplets); } catch (e4) {}
                try { sp.setProperty("multiplets.integral.label.show", showMultiplets); } catch (e5) {}

                // Compute symmetric horizontal zoom & solvent-safe vertical zoom
                var meas = SIExport.measureCompoundPeaks(sp, nuc, solvName);
                var maxShift = meas.shifts.length ? Math.max.apply(null, meas.shifts) : (nuc === "1H" ? 8.5 : 190.0);
                if (nuc === "1H") {
                    var intsZ = sp.integrals();
                    if (intsZ) {
                        for (var iz = 0; iz < intsZ.count; iz++) {
                            var ivZ = new Integral(intsZ.at(iz));
                            var hiZ = SIExport.num(ivZ.rangeMax(1));
                            if (hiZ !== null && hiZ <= 16.0 && hiZ > maxShift) { maxShift = hiZ; }
                        }
                    }
                }

                var zLow, zHigh;
                if (nuc === "1H") {
                    var baseHiH = Math.max(8.5, Math.ceil((maxShift + 0.7) * 2.0) / 2.0);
                    zLow = range1H ? Math.min(range1H[0], range1H[1]) : -0.5;
                    zHigh = range1H ? Math.max(range1H[0], range1H[1]) : (baseHiH + 0.25);
                    if (!docRanges.h) {
                        docRanges.h = range1H ? { lo: zLow, hi: zHigh } : { lo: -0.2, hi: baseHiH };
                    }
                } else {
                    if (isDept && docRanges.c) {
                        // Match DEPT horizontal axis to BB 13C range so stacked traces align
                        zLow = docRanges.c.lo - 3.0;
                        zHigh = docRanges.c.hi + 3.0;
                    } else {
                        var baseHiC = Math.min(230.0, Math.max(150.0, Math.ceil((maxShift + 12.0) / 10.0) * 10.0));
                        zLow = range13C ? Math.min(range13C[0], range13C[1]) : -5.0;
                        zHigh = range13C ? Math.max(range13C[0], range13C[1]) : (baseHiC + 5.0);
                        if (!isDept && !docRanges.c) {
                            docRanges.c = range13C ? { lo: zLow, hi: zHigh } : { lo: -2.0, hi: baseHiC };
                        }
                    }
                }
                rec.zoom_x = [Number(zLow.toFixed(2)), Number(zHigh.toFixed(2))];
                try { sp.horzZoom(zLow, zHigh); } catch (ehz) {}

                // Vertical zoom: protect stacked specCount > 1 offsets; normalize standalone BB 13C & dilute 1H
                if (sc === 1) {
                    if (nuc === "13C" && !isDept && meas.maxInt > 0) {
                        var cSt = SIExport.measure13CStats(sp, solvName);
                        try {
                            if (cSt && cSt.sigma > 0) {
                                sp.vertZoom(-Math.max(meas.maxInt * 0.06, 4.5 * cSt.sigma), meas.maxInt / 0.68);
                            } else {
                                sp.vertZoom(-meas.maxInt * 0.08, meas.maxInt / 0.68);
                            }
                        } catch (evc) {
                            try { sp.fitToHighestCompound(); } catch (ef) {}
                        }
                    } else if (nuc === "13C" && isDept) {
                        try { sp.fitToHeight(); } catch (efd) {}
                    } else if (nuc === "1H" && meas.maxInt > 0) {
                        // Uniform 70% scaling for ALL 1H spectra (excludes TMS, residual solvent & H2O peaks
                        // so trace natural products are never squashed while keeping real compound peak tops intact!)
                        try {
                            sp.vertZoom(-meas.maxInt * 0.14, meas.maxInt / 0.70);
                        } catch (evh) {
                            try { sp.fitToHighestCompound(); } catch (efh) {}
                        }
                    } else {
                        try { sp.fitToHighestCompound(); } catch (ef1) { try { sp.fitToHeight(); } catch (ef2) {} }
                    }
                }
                try { sp.update(); } catch (eu) {}
                if (sc === 1 && nuc === "1H" && !clean1HSpec) { clean1HSpec = sp; }
                if (sc === 1 && nuc === "13C" && !isDept && !clean13CSpec) { clean13CSpec = sp; }
            }

            // Re-align any DEPT item placed BEFORE BB on the same stacked page
            if (isStackedPage && docRanges.c) {
                for (var jj = 0; jj < items.length; jj++) {
                    var spR = new NMRSpectrum(items[jj]);
                    if (spR.isValid() && spR.dimCount === 1 && SIExport.text(spR.nucleus(1, false)) === "13C") {
                        try { spR.horzZoom(docRanges.c.lo - 3.0, docRanges.c.hi + 3.0); spR.update(); } catch (erz) {}
                    }
                }
            }
            pageRecords.push(rec);
        }

        // Pass 2: Style 2D spectra (hide title, KEEP F1 vertical ppm axis, normalize fat contours, sync 1D ranges)
        if (include2D) {
            for (var p2 = 0; p2 < pages.length; p2++) {
                var p2Info = SIExport.inspectPage(pages[p2], p2 + 1);
                if (!p2Info.has_2d) { continue; }
                var items2 = pages[p2].itemsByName("NMR Spectrum");
                for (var j2 = 0; j2 < items2.length; j2++) {
                    var sp2 = new NMRSpectrum(items2[j2]);
                    if (!sp2.isValid() || sp2.dimCount !== 2) { continue; }

                    var tag2 = SIExport.classify2DTag(sp2);
                    if (hideTitle) { try { sp2.setProperty("title.visible", false); } catch (et2) {} }
                    // Normalize anomalously fat/crushed 2D contours
                    var contourAdjusted = false;
                    try {
                        var curLw = Number(sp2.getProperty("contours.lineWidth"));
                        if (!isFinite(curLw) || curLw > 1.0) {
                            sp2.setProperty("contours.lineWidth", 0.65);
                            contourAdjusted = true;
                        }
                        var curSc = Number(sp2.getProperty("contours.scaling"));
                        if (!isFinite(curSc) || curSc < 1.15) {
                            sp2.setProperty("contours.scaling", 1.38);
                            contourAdjusted = true;
                        }
                    } catch (ecnt) {}

                    // Optional clean external 1D trace linking (off by default to preserve exact 2D calibration)
                    var tracesLinked = false;
                    var nucY = SIExport.text(sp2.nucleus(1, false)).toUpperCase();
                    var nucX = SIExport.text(sp2.nucleus(2, false)).toUpperCase();
                    if (linkTraces) {
                        try {
                            if (nucX.indexOf("1H") >= 0 && clean1HSpec) { sp2.setTrace(2, clean1HSpec); tracesLinked = true; }
                            if (nucY.indexOf("13C") >= 0 && clean13CSpec) { sp2.setTrace(1, clean13CSpec); tracesLinked = true; }
                            else if (nucY.indexOf("1H") >= 0 && clean1HSpec) { sp2.setTrace(1, clean1HSpec); tracesLinked = true; }
                            if (tracesLinked) { sp2.updateTraces(); }
                        } catch (etr) {}
                    }

                    var full2 = null;
                    try { full2 = sp2.getFullScaleLimits(); } catch (ef2) {}
                    var xLo = full2 ? full2.fromX : -0.2;
                    var xHi = full2 ? full2.toX : 10.0;
                    var yLo = full2 ? full2.fromY : -0.2;
                    var yHi = full2 ? full2.toY : 10.0;

                    if (nucX.indexOf("1H") >= 0 && docRanges.h) { xLo = docRanges.h.lo; xHi = docRanges.h.hi; }
                    else if (nucX.indexOf("13C") >= 0 && docRanges.c) { xLo = docRanges.c.lo; xHi = docRanges.c.hi; }
                    if (nucY.indexOf("1H") >= 0 && docRanges.h) { yLo = docRanges.h.lo; yHi = docRanges.h.hi; }
                    else if (nucY.indexOf("13C") >= 0 && docRanges.c) { yLo = docRanges.c.lo; yHi = docRanges.c.hi; }

                    try { sp2.horzZoom(xLo, xHi); } catch (ex2) {}
                    try { sp2.vertZoom(yLo, yHi); } catch (ey2) {}
                    try { sp2.update(); } catch (eu2) {}

                    var w2 = [];
                    if (nucY.indexOf("13C") >= 0 && freqs1DSeen["13C_STD"] && p2Info.freq_f1 && freqs1DSeen["13C_STD"] !== p2Info.freq_f1) {
                        w2.push(tag2 + " F1 13C (" + p2Info.freq_f1 + " MHz) differs from 1D 13C (" + freqs1DSeen["13C_STD"] + " MHz); dual-instrument acquisition confirmed in metadata.");
                    }
                    if (nucX.indexOf("1H") >= 0 && freqs1DSeen["1H_STD"] && p2Info.freq_f2 && freqs1DSeen["1H_STD"] !== p2Info.freq_f2) {
                        w2.push(tag2 + " F2 1H (" + p2Info.freq_f2 + " MHz) differs from 1D 1H (" + freqs1DSeen["1H_STD"] + " MHz).");
                    }

                    pageRecords.push({
                        idx: p2,
                        page: p2 + 1,
                        dim: 2,
                        tag: tag2,
                        item_count: p2Info.item_count,
                        spec_count_max: p2Info.spec_count_max,
                        is_stacked: false,
                        title: SIExport.text(pages[p2].title).replace(/[\r\n]/g, " "),
                        solv: p2Info.solvents.length ? p2Info.solvents[0] : "",
                        nuc_f1: p2Info.nuc_f1,
                        nuc_f2: p2Info.nuc_f2,
                        freq_f1: p2Info.freq_f1,
                        freq_f2: p2Info.freq_f2,
                        freqs_1d: [],
                        pulse_sequences: p2Info.pulse_sequences,
                        stored_peaks: p2Info.peak_count_total,
                        contour_adjusted: contourAdjusted,
                        traces_linked: tracesLinked,
                        zoom_x: [Number(xLo.toFixed(2)), Number(xHi.toFixed(2))],
                        zoom_y: [Number(yLo.toFixed(2)), Number(yHi.toFixed(2))],
                        checks: [],
                        warnings: w2
                    });
                }
            }
        }

        pageRecords.sort(function (a, b) { return a.idx - b.idx; });
        doc.update();

        var savedPdf = "";
        if (entry.output_pdf) {
            serialization.save(entry.output_pdf, "pdf");
            if (File.exists(entry.output_pdf)) { savedPdf = entry.output_pdf; }
        }
        var savedMnova = "";
        if (entry.output_mnova) {
            serialization.save(entry.output_mnova, "mnova");
            if (File.exists(entry.output_mnova)) { savedMnova = entry.output_mnova; }
        }

        return {
            stem: stem,
            source_path: srcPath,
            status: "OK",
            orig_page_count: origPageCount,
            final_page_count: pages.length,
            removed_pages: removedPages,
            doc_ranges: docRanges,
            pages: pageRecords,
            nmr_text_lines: nmrTextLines,
            saved_pdf: savedPdf,
            saved_mnova: savedMnova,
            warnings: warnings,
            elapsed_ms: (new Date()).getTime() - t0
        };
    } catch (e) {
        return {
            stem: stem,
            source_path: srcPath,
            status: "ERROR",
            error: String(e),
            pages: [],
            nmr_text_lines: []
        };
    } finally {
        if (doc) { try { doc.destroy(); } catch (ed) {} }
        if (locked) { try { Application.unlockDocument(); } catch (eu) {} }
    }
};

function runExport(requestPath) {
    var resultPath = String(requestPath) + ".result";
    try {
        var req = JSON.parse(SIExport.readUtf8(String(requestPath)));
        var opts = req.options || {};
        var files = req.files || [];
        var results = [];
        for (var i = 0; i < files.length; i++) {
            results.push(SIExport.exportOneFile(files[i], opts));
        }
        var payload = {
            schema: "edit-si-mnova-export/2.0",
            mode: "preserve-processed-display-audit",
            options: opts,
            results: results
        };
        if (req.output_json) {
            SIExport.writeUtf8(req.output_json, JSON.stringify(payload, null, 2));
        }
        SIExport.writeUtf8(resultPath, JSON.stringify({ status: "OK", output_json: req.output_json || "", file_count: results.length }));
    } catch (e) {
        SIExport.writeUtf8(resultPath, JSON.stringify({ status: "ERROR", error: String(e) }));
    }
}

// Legacy compatibility wrapper for old pipe-delimited request.txt callers
function batchSpectra(request) {
    var lines = SIExport.readUtf8(String(request)).replace(/\r/g, "").split("\n");
    var pdfOutDir = lines[0];
    var txtOutPath = lines[1];
    var files = [];
    for (var k = 2; k < lines.length; k++) {
        if (!lines[k]) { continue; }
        var v = lines[k].split("|");
        files.push({
            source_path: v[0],
            stem: v[1],
            output_pdf: pdfOutDir + "/" + v[1] + ".pdf"
        });
    }
    var opts = { include_dept: false, keep_duplicates: true, hide_title: true, hide_1d_yaxis: true, drop_impurities: true };
    var metadata = [], nmrBlocks = [];
    for (var i = 0; i < files.length; i++) {
        var r = SIExport.exportOneFile(files[i], opts);
        if (r.status === "OK") {
            if (r.nmr_text_lines.length) {
                nmrBlocks.push(r.stem + "\n" + r.nmr_text_lines.join("\n"));
            }
            for (var j = 0; j < r.pages.length; j++) {
                var p = r.pages[j];
                metadata.push([
                    r.stem, p.page, p.dim, p.tag, p.solv,
                    p.freq_f1 || "", p.freq_f2 || "",
                    (p.pulse_sequences || []).join("+"),
                    p.item_count || 0
                ].join("\t"));
            }
        } else {
            metadata.push([r.stem, "ERROR", r.error].join("\t"));
        }
    }
    SIExport.writeUtf8(pdfOutDir + "/inventory.tsv", metadata.join("\n"));
    if (txtOutPath) { SIExport.writeUtf8(txtOutPath, nmrBlocks.join("\n\n") + "\n"); }
}
