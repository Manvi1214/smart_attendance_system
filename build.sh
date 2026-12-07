#!/usr/bin/env bash
# Render build script for Smart Attendance (full-stack Flask + TensorFlow/OpenCV)
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

# mtcnn declares opencv-python as a dependency, which requires X11/libGL on Linux.
# Remove GUI OpenCV packages and ensure headless OpenCV is cleanly installed.
pip uninstall -y opencv-python opencv-contrib-python || true
pip install --force-reinstall --no-deps opencv-python-headless==4.9.0.80

# Verify critical imports succeed before starting Gunicorn
python -c "import app, cv2, scipy, pkg_resources, mtcnn, keras_facenet; print('Render build import check passed')"
