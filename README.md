# NDBC Directional Spectra App

Updated files for the THREDDS timeout issue.

## What changed

- `ndbc_io.py` now tries NDBC THREDDS/OPeNDAP first.
- If that connection times out or fails, it falls back to downloading the same NetCDF file over HTTP from the THREDDS `fileServer` endpoint.
- `app.py` now passes both dataset URLs and shows both in the app.
- `plotting.py` keeps the fix for plotting a squeezed 2D spectrum on an existing polar axis.
- `requirements.txt` now includes `requests` for the HTTP fallback.

## Replace in your project

Copy these files into your existing app folder and overwrite the old ones:

- `app.py`
- `ndbc_io.py`
- `plotting.py`
- `requirements.txt`

## Install and run

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

## Notes

Your existing `buoys.py` can stay as it is.
