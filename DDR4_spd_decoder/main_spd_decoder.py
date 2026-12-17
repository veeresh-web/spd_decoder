"""Host-PC DDR4 SPD functional test and report generator."""

import argparse
import csv
import sys

from datetime import datetime, timezone
from pathlib import Path

from spd_decoder_constants import (
    SPD_SIZE,
    DDR4_TYPE,
    TARGET_CONFIG
)

from spd_decoder_decoder import decode_spd
from spd_decoder_validator import validate_spd
from spd_decoder_report import generate_report


PROJECT_DIR = Path(__file__).resolve().parent

def main():

    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "spd_file",
        type=Path,
        nargs="?",
        default=PROJECT_DIR /
        "input/ddr4_16gb_3200_spd.bin"
    )

    parser.add_argument(
        "--reference",
        type=Path,
        help="Original encoder image for readback comparison"
    )

    parser.add_argument(
        "--dump",
        action="store_true",
        help="Include all 512 bytes in TXT report"
    )

    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_DIR / "output"
    )

    args = parser.parse_args()

    rows = []
    details = ""

    stamp = datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")

    def record(name, expected, actual, status):

        rows.append({
            "test_id": f"SPD-{len(rows) + 1:02d}",
            "test_parameter": name,
            "expected": expected,
            "actual": actual,
            "status": status
        })

        print(
            f"{name:<32}: {status} "
            f"(actual: {actual})"
        )

    def check(name, expected, actual):

        record(
            name,
            expected,
            actual,
            "PASS" if actual == expected else "FAIL"
        )

    print("=" * 70)
    print("Q TECHNOLOGIES R&D - DDR4 SPD FUNCTIONAL TEST")
    print(f"Input: {args.spd_file}")
    print(f"UTC: {stamp}")
    print("=" * 70)

    try:

        spd = args.spd_file.read_bytes()

        check(
            "SPD Binary Size (bytes)",
            SPD_SIZE,
            len(spd)
        )

        if len(spd) != SPD_SIZE:

            raise ValueError(
                f"Expected {SPD_SIZE} bytes, "
                f"received {len(spd)}"
            )

        check(
            "DDR4 Memory Type",
            f"0x{DDR4_TYPE:02X}",
            f"0x{spd[2]:02X}"
        )

        if spd[2] != DDR4_TYPE:

            raise ValueError(
                "Input is not DDR4 SPD"
            )

        if args.reference is None:

            record(
                "EEPROM Readback Comparison",
                "512 identical bytes",
                "No reference supplied",
                "NOT RUN"
            )

        else:

            try:

                reference = args.reference.read_bytes()

                check(
                    "Reference Size (bytes)",
                    SPD_SIZE,
                    len(reference)
                )

                if len(reference) == SPD_SIZE:

                    mismatches = sum(
                        a != b
                        for a, b in zip(spd, reference)
                    )

                    check(
                        "Readback Mismatched Bytes",
                        0,
                        mismatches
                    )

                else:

                    record(
                        "Readback Mismatched Bytes",
                        0,
                        "Invalid reference size",
                        "NOT RUN"
                    )

            except OSError as exc:

                record(
                    "Reference File Read",
                    "Readable file",
                    str(exc),
                    "FAIL"
                )

        result = decode_spd(spd)

        record(
            "SPD Decoding",
            "Decoded dictionary",
            "Completed",
            "PASS"
        )

        for key, label in (
            ("base_crc", "Base CRC Verification"),
            ("module_crc", "Module CRC Verification")
        ):

            if (
                key == "module_crc"
                and result["bytes_used"] == 128
            ):

                record(
                    label,
                    "Applicable CRC",
                    "Not declared",
                    "NOT RUN"
                )

                continue

            crc = result[key]

            record(
                label,
                f"0x{crc['stored']:04X}",
                f"0x{crc['calculated']:04X}",
                "PASS" if crc["valid"] else "FAIL"
            )

        for field, expected in TARGET_CONFIG.items():

            check(
                field,
                expected,
                result.get(field)
            )

        validation = validate_spd(result)

        check(
            "SPD Validation",
            "PASS",
            validation["status"]
        )

        check(
            "Target Validation",
            "PASS",
            validation["target_status"]
        )

        print(
            f"Total Errors: "
            f"{validation['error_count']}"
        )

        print(
            f"Total Warnings: "
            f"{validation['warning_count']}"
        )

        for key, label in (
            ("errors", "ERROR"),
            ("warnings", "WARNING"),
            ("target_errors", "TARGET MISMATCH")
        ):

            for message in validation[key]:

                print(f"[{label}] {message}")

        details = generate_report(
            result,
            validation,
            include_dump=args.dump
        )

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError
    ) as exc:

        record(
            "SPD Processing",
            "Successful processing",
            str(exc),
            "FAIL"
        )

        details = f"SPD processing stopped: {exc}"

    status = (
        "FAIL"
        if any(
            r["status"] == "FAIL"
            for r in rows
        )
        else "PASS"
    )

    rows.append({
        "test_id": "OVERALL",
        "test_parameter": "SPD functional result",
        "expected": "PASS",
        "actual": status,
        "status": status
    })
    
    try:

        args.output_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        txt_path = (
            args.output_dir / "spd_report.txt"
        )

        csv_path = (
            args.output_dir / "spd_test_log.csv"
        )

        summary = "\n".join(
            f"{r['test_parameter']}: {r['status']} | "
            f"expected={r['expected']} | "
            f"actual={r['actual']}"
            for r in rows
        )

        # Save text report

        txt_path.write_text(
            f"UTC: {stamp}\n"
            f"Input: {args.spd_file}\n"
            f"Reference: {args.reference}\n\n"
            f"{details}\n\n"
            f"FUNCTIONAL SUMMARY\n{summary}\n",
            encoding="utf-8"
        )

        # Save CSV report

        with csv_path.open(
            "w",
            newline="",
            encoding="utf-8"
        ) as handle:

            fields = [
                "timestamp_utc",
                "input_file",
                "reference_file",
                "test_id",
                "test_parameter",
                "expected",
                "actual",
                "status"
            ]

            writer = csv.DictWriter(
                handle,
                fieldnames=fields
            )

            writer.writeheader()

            for row in rows:

                writer.writerow({
                    "timestamp_utc": stamp,
                    "input_file": str(args.spd_file),
                    "reference_file": str(
                        args.reference or ""
                    ),
                    **row
                })

        print(f"TXT Report: {txt_path}")
        print(f"CSV Log:    {csv_path}")

    except OSError as exc:

        print(
            f"Report saving: FAIL ({exc})",
            file=sys.stderr
        )

        print("OVERALL RESULT: FAIL")

        return 1

    print("=" * 70)

    print(f"OVERALL RESULT: {status}")

    print(
        "Scope: SPD file validation; "
        "not a DRAM or live MCU hardware test."
    )

    print("=" * 70)

    return 0 if status == "PASS" else 1

if __name__ == "__main__":
    sys.exit(main())        
   