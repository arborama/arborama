#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Fit Jucker et al. (2017)'s model form, ln D = ln a + b ln(H x CD), to the USDA Forest Service Urban Tree Database
(McPherson, van Doorn and Peper 2016, RDS-2016-0005, file Data/TS3_Raw_tree_data.csv): the `usda_utd_urban`
allometry preset. Usage: fit_utd_allometry.py <TS3_Raw_tree_data.csv>"""
import csv
import math
import sys

import numpy as np


def main(path):
    rows = list(csv.DictReader(open(path, encoding="latin-1")))
    for grp, pref in (("broadleaf", "B"), ("conifer", "C")):
        x, y = [], []
        for r in rows:
            try:
                d, h, cd, d2 = float(r["DBH (cm)"]), float(r["TreeHt (m)"]), float(r["AvgCdia (m)"]), float(r["dbh2"])
            except ValueError:
                continue
            if r["TreeType"].startswith(pref) and d > 2 and h > 1.5 and cd > 0.5 and d2 <= 0:
                x.append(math.log(h * cd))
                y.append(math.log(d))
        x, y = np.array(x), np.array(y)
        b, a = np.polyfit(x, y, 1)
        s = math.sqrt(((y - (a + b * x)) ** 2).sum() / (len(x) - 2))
        print(f"{grp}: a = {math.exp(a):.4f}, b = {b:.4f}, s = {s:.4f}, n = {len(x)}")


if __name__ == "__main__":
    main(sys.argv[1])
