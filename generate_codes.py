#!/usr/bin/env python3
"""Generate activation codes for CramKit.

Usage:
    python3 generate_codes.py 50           # generate 50 single-use codes
    python3 generate_codes.py 20 semester  # generate 20 semester-unlimited codes
    python3 generate_codes.py 50 --csv codes.csv  # export to CSV for 面包多
"""

import csv
import sys
from models import init_db, generate_codes


def main():
    if len(sys.argv) < 2:
        print('Usage: python3 generate_codes.py <count> [plan] [--csv file.csv]')
        print('  plan: single (default) or semester')
        print('  --csv: export codes to CSV for 面包多 bulk upload')
        sys.exit(1)

    count = int(sys.argv[1])
    plan = 'single'
    csv_path = None

    for arg in sys.argv[2:]:
        if arg == '--csv':
            csv_path = sys.argv[sys.argv.index('--csv') + 1]
        elif arg in ('single', 'semester'):
            plan = arg

    init_db()
    codes = generate_codes(count, plan)

    print(f'\nGenerated {len(codes)} activation code(s) [{plan}]:\n')
    for c in codes:
        print(f'  {c}')

    if csv_path:
        with open(csv_path, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['code', 'plan'])
            for c in codes:
                writer.writerow([c, plan])
        print(f'\nCSV exported to: {csv_path}')
        print('Upload this file to 面包多 for automatic delivery.')

    print(f'\nDone.')


if __name__ == '__main__':
    main()
