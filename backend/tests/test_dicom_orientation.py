"""DICOM Image Orientation (Patient) must be two orthogonal unit vectors (PS3.3 C.7.6.2.1.1). Anything else is
refused as INVALID_ORIENTATION, never normalised. Positions in this fixture are written out explicitly (true 4 mm
spacing along a hand-derived normal), so the expected geometry does not come from the code under test.
Every DICOM object is generated here: 4x4 synthetic pixels, no patient data."""

import math

import numpy as np
import pydicom
import pytest
from pydicom.dataset import FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid

from app.services.dicom_series import (
    DIRECTION_COSINE_TOLERANCE,
    assemble_series,
    valid_direction_cosines,
)

STEP_MM = 4.0
C, S = math.cos(math.radians(30)), math.sin(math.radians(30))
# orientation (row, column) -> the unit slice normal, derived by hand (row x column)
VALID = {
    "axial": ([1, 0, 0, 0, 1, 0], (0, 0, 1)),
    "coronal": ([1, 0, 0, 0, 0, -1], (0, 1, 0)),
    "sagittal": ([0, 1, 0, 0, 0, -1], (-1, 0, 0)),
    "oblique": ([1, 0, 0, 0, C, S], (0, -S, C)),
}


def _dataset(series_uid, orientation, position):
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = pydicom.uid.CTImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = pydicom.Dataset()
    ds.file_meta = meta
    ds.SOPClassUID, ds.SOPInstanceUID = meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID
    ds.SeriesInstanceUID, ds.StudyInstanceUID, ds.Modality = series_uid, "1.2.826.0.1.3680043.10.1.2", "CT"
    ds.ImageOrientationPatient = [float(v) for v in orientation]
    ds.ImagePositionPatient = [float(v) for v in position]
    ds.PixelSpacing, ds.Rows, ds.Columns = [0.8, 0.7], 4, 4
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 0
    ds.PixelData = np.zeros((4, 4), dtype=np.uint16).tobytes()
    return ds


def _series(tmp_path, orientations, normal, reverse=False):
    """One slice per orientation, at 0, 4, 8, ... mm along the given (true, unit) normal."""
    uid = generate_uid()
    datasets = [_dataset(uid, orientation, np.array([-10.0, 20.0, 5.0]) + np.asarray(normal, float) * STEP_MM * k)
                for k, orientation in enumerate(orientations)]
    paths = []
    for number, ds in enumerate(reversed(datasets) if reverse else datasets):
        path = tmp_path / f"slice-{number}.dcm"
        ds.save_as(path, enforce_file_format=True)
        paths.append(path)
    return paths


@pytest.mark.parametrize("name", sorted(VALID))
@pytest.mark.parametrize("reverse", [False, True])
def test_valid_orientations_assemble_with_the_true_4_mm_slice_column(tmp_path, name, reverse):
    orientation, normal = VALID[name]
    report = assemble_series(_series(tmp_path, [orientation] * 4, normal, reverse=reverse))
    assert report["status"] == "ASSEMBLED", report["issues"]
    slice_column = np.array(report["affine_lps_mm"])[:3, 2]
    assert np.linalg.norm(slice_column) == pytest.approx(STEP_MM, abs=1e-4)
    assert np.allclose(slice_column, np.asarray(normal) * STEP_MM, atol=1e-4)
    assert report["spacing_mm"]["slice"] == pytest.approx(STEP_MM, abs=1e-4)


@pytest.mark.parametrize("orientation", [
    [2, 0, 0, 0, 2, 0],              # non-unit: assembled before as a 16 mm step and a 64 mm slice column
    [1, 0, 0, C, S, 0],              # unit but not perpendicular (60 degrees apart)
    [0, 0, 0, 0, 1, 0],              # zero-length row
    [1, 0, 0, 1, 0, 0],              # parallel
    [1, 0, 0, -1, 0, 0],             # antiparallel
    [1 - 2 * DIRECTION_COSINE_TOLERANCE, 0, 0, 0, 1, 0],  # just outside the rounding tolerance
])
def test_malformed_direction_cosines_are_refused_not_normalised(tmp_path, orientation):
    report = assemble_series(_series(tmp_path, [orientation] * 4, (0, 0, 1)))
    assert report["status"] == "REJECTED" and report["issues"] == ["INVALID_ORIENTATION"]
    assert "affine_lps_mm" not in report


def test_vendor_rounding_within_tolerance_is_accepted_and_kept_as_written(tmp_path):
    rounded = [1 - DIRECTION_COSINE_TOLERANCE / 2, 0, 0, 0, 1 + DIRECTION_COSINE_TOLERANCE / 2, 0]
    report = assemble_series(_series(tmp_path, [rounded] * 4, (0, 0, 1)))
    assert report["status"] == "ASSEMBLED"
    assert report["orientation_cosines"][0] == pytest.approx(rounded[0], abs=1e-6)  # not silently normalised


def test_a_malformed_orientation_in_a_later_slice_refuses_the_series(tmp_path):
    axial, _ = VALID["axial"]
    report = assemble_series(_series(tmp_path, [axial, axial, axial, [2, 0, 0, 0, 2, 0]], (0, 0, 1)))
    assert report["issues"] == ["INVALID_ORIENTATION"]


def test_valid_but_different_orientations_are_still_inconsistent(tmp_path):
    report = assemble_series(_series(tmp_path, [VALID["axial"][0]] * 2 + [VALID["oblique"][0]] * 2, (0, 0, 1)))
    assert report["issues"] == ["INCONSISTENT_ORIENTATION"]


@pytest.mark.parametrize("values", [
    [math.nan, 0, 0, 0, 1, 0], [math.inf, 0, 0, 0, 1, 0], [1, 0, 0, 0, 1], [1, 0, 0, 0, 1, 0, 0],
])
def test_non_finite_or_wrong_length_vectors_are_invalid(values):
    assert valid_direction_cosines(np.asarray(values, dtype=float)) is False
    assert valid_direction_cosines(None) is False


@pytest.mark.parametrize("orientation, expected", [
    (VALID["oblique"][0], "DICOM_PATIENT_COORDINATES"),
    ([2, 0, 0, 0, 2, 0], "DICOM_ORIENTATION_INVALID"),
    ([1, 0, 0, 1, 0, 0], "DICOM_ORIENTATION_INVALID"),
])
def test_a_single_image_claims_patient_coordinates_only_for_valid_cosines(tmp_path, orientation, expected):
    from app.services.imaging_readers import read_metadata

    path = tmp_path / "single.dcm"
    _dataset(generate_uid(), orientation, (0, 0, 0)).save_as(path, enforce_file_format=True)
    assert read_metadata(path)["spatial_metadata"] == expected


def test_missing_orientation_is_refused_as_missing_geometry(tmp_path):
    uid = generate_uid()
    paths = []
    for k in range(3):
        ds = _dataset(uid, VALID["axial"][0], (0, 0, STEP_MM * k))
        del ds.ImageOrientationPatient
        path = tmp_path / f"slice-{k}.dcm"
        ds.save_as(path, enforce_file_format=True)
        paths.append(path)
    assert assemble_series(paths)["issues"] == ["NO_DICOM_GEOMETRY"]
