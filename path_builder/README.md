# LEDSS Control Pattern Generator

A standalone GUI application for generating LEDSS solar simulator control patterns from TMY weather data.

![LEDSS Control Pattern Generator](https://img.shields.io/badge/Python-3.8+-blue.svg)
![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey.svg)

## Overview

This application generates precise control patterns for the LEDSS (LED Solar Simulator) system by:
- Loading TMY (Typical Meteorological Year) weather files
- Calculating solar positions for any day of the year
- Interpolating from experimental calibration data to determine optimal channel values
- Exporting control files in the exact format required by LEDSS hardware

## Features

- **🌍 Global Weather Support**: Load EPW weather files for any location worldwide
- **📅 Flexible Day Selection**: Choose specific dates or automatically find maximum irradiance days
- **🎯 LEDSS Format Output**: Generates properly formatted CSV files (108 columns: minute + positions + 105 channels)
- **⚡ Speed Variations**: Automatically creates 2X, 3X, 4X, 5X, and 10X speed-up versions
- **📊 Real-time Visualization**: Interactive plots showing sunpath and channel mapping
- **🔬 Calibration-based**: Uses real experimental data for accurate channel interpolation
- **💻 User-friendly GUI**: Intuitive interface with progress tracking

## Installation

### Option 1: Conda Environment (Recommended)

1. **Create a new conda environment:**
```bash
conda create -n ledss_gui python=3.9
conda activate ledss_gui
```

2. **Install dependencies:**
```bash
# Core scientific packages
conda install pandas numpy matplotlib scipy

# Solar modeling library
conda install -c conda-forge pvlib-python

# GUI toolkit (usually included with Python)
conda install tk
```

3. **Verify installation:**
```bash
python -c "import pandas, numpy, matplotlib, scipy, pvlib, tkinter; print('All dependencies installed successfully!')"
```

### Option 2: Pip Installation

```bash
# Create virtual environment
python -m venv ledss_env
source ledss_env/bin/activate  # On Windows: ledss_env\Scripts\activate

# Install dependencies
pip install pandas>=1.5.0 numpy>=1.20.0 matplotlib>=3.5.0 scipy>=1.8.0 pvlib>=0.9.0
```

## Usage

### 1. Launch the Application
```bash
conda activate ledss_gui  # If using conda
python ledss_control_pattern_gui.py
```

### 2. Configure Inputs
- **TMY Weather File**: Choose data source:
  - **Local File**: Click "Browse" to select an EPW weather file from your computer
  - **Database (Map)**: Click "Open Map Selector" to find and download weather data from global database
- **Day Selection**: Choose between:
  - **Specific Day**: Select exact month and day
  - **Maximum Irradiance Day (Global)**: Automatically finds peak GHI day in entire year
  - **Maximum Irradiance Day (±10 days)**: Finds peak GHI day within ±10 days of selected date
- **Output Directory**: Choose where to save generated files

### 3. Using the Map Selector (Database Option)

The interactive map selector allows you to find weather stations from a global database of 50,000+ locations:

1. **Select "Database (Map)"** as your TMY source
2. **Click "Open Map Selector"** to launch the station finder
3. **Choose search method**:
   - **Interactive Map**: Opens browser with clickable world map (requires folium)
   - **Coordinate Search**: Enter latitude/longitude directly
4. **Set search radius** (10-500 km) to find nearby stations
5. **Select station** from the results list
6. **Automatic download**: TMY file downloads and loads automatically

**Map Selector Features:**
- 🌍 **Global Coverage**: 50,000+ weather stations worldwide
- 📍 **Precise Location**: Click anywhere on world map or enter coordinates  
- 🎯 **Adjustable Radius**: Find stations within 10-500 km of your location
- 📊 **Distance Sorting**: Results sorted by proximity to your selected point
- 🔄 **Automatic Download**: Selected TMY files download and load seamlessly

### 4. Generate Control Pattern
- Click "Generate Control Pattern"
- Monitor progress in the status bar
- View results in the Summary and Visualization tabs

## Output Files

The application generates several files for each run:

### Main Control Files
- `ledss_control_pattern_MM-DD.csv` - Main control file (LEDSS format)
- `ledss_control_pattern_MM-DD_with_timestamps.csv` - Reference file with timestamps

### Speed Variations
- `ledss_control_pattern_MM-DD_2X.csv` - 2X speed (every 2nd minute)
- `ledss_control_pattern_MM-DD_3X.csv` - 3X speed (every 3rd minute)
- `ledss_control_pattern_MM-DD_4X.csv` - 4X speed (every 4th minute)
- `ledss_control_pattern_MM-DD_5X.csv` - 5X speed (every 5th minute)
- `ledss_control_pattern_MM-DD_10X.csv` - 10X speed (every 10th minute)

### Visualization
- `ledss_control_pattern_MM-DD_plot.png` - High-resolution plot (300 DPI)

## File Format Details

### LEDSS Control Format
Each CSV file contains 108 columns:
1. `minute` - Sequential minute counter (0-based)
2. `x_position` - Azimuth angle (°, South=0, East=90, West=-90)
3. `y_position` - Elevation angle (°, Horizon=0, Zenith=90)
4. `IR_1` through `IR_35` - Infrared channel values (0-35)
5. `CW_1` through `CW_35` - Cool white channel values (0-61)
6. `WW_1` through `WW_35` - Warm white channel values (0-61)

**Format**: Semicolon-separated, no headers (ready for LEDSS import)

## Calibrated patterns from the command line (`generate_pattern_cli.py`)

`ledss_pattern_core.py` holds the sun path, channel mapping and file format as plain functions; `generate_pattern_cli.py` wraps them. Use these when the delivered irradiance has to follow the target, e.g. for collector tests.

What differs from the GUI:
- **Facade azimuth** is a parameter (`--facade-azimuth`, default 180 = due south, same as before).
- **Azimuth limit**: minutes with the sun more than 78° from the facade normal (beyond the LEDSS travel) are dropped (`--azimuth-limit`, default 78; `--no-azimuth-limit` keeps ±90° as before). The GUI has the same setting.
- **Calibrated channel mapping** instead of the binned (100 W/m²), rounded-up (10 % steps) or dummy mapping. Two constants from a normal-incidence pyranometer calibration: `k_ratio` (irradiance of IR 14 / WW 30 / CW 43 at scale 1) and `k_white` (irradiance of IR 0 / WW 30 / CW 43 at scale 1). Above the ratio threshold the fixed ratio is scaled in 1 % steps; below it, white channels only; below the white threshold, off. No channel is ever set between 0 and 10 %.
- **No silent dummy fallback**: a calibration file, explicit constants, or `--provisional` (thesis Phase 1 estimates; output files are marked `PROVISIONAL`) is required.
- **Hall setpoint file** (`hall_setpoint_<tag>.csv`, TMY dry-bulb per minute) next to the pattern.
- `--start/--end` cut a time window; `--convert` turns a `_with_timestamps` reference file into the import format; `--validate` checks an import file (108 columns, minute counter, positions, modules equal, 10 % floor).

Calibration file columns: `series` (`ratio` or `white`), `IR`, `WW`, `CW`, `G_mean_Wm2`.

```bash
python generate_pattern_cli.py --epw basel.epw --month 8 --day 10 --calibration cal.csv --out ./patterns
python -m pytest tests -q        # LEDSS_TEST_EPW=<epw> enables the sun path tests
```

The GUI now also has a facade azimuth field and asks before generating with dummy calibration values.

**Channel order:** the import file is IR, CW, WW; reference files and the simulator log are IR, WW, CW.

## Calibration Data

The application uses pre-loaded experimental calibration data from:
`bipv_heat_experiment_log_20250925.csv`

This file contains measured channel values for various combinations of:
- **Irradiance levels**: 0-1000 W/m²
- **Azimuth angles**: 0-45°
- **Elevation angles**: 15-72°

## Technical Details

### Interpolation Method
- **3D Linear Interpolation** with nearest-neighbor fallback
- **Input**: (Irradiance, Azimuth, Elevation) from solar calculations
- **Output**: (IR, WW, CW) channel values
- **Bounds checking**: Clips values to reasonable ranges with 10% extrapolation

### Solar Calculations
- Uses **pvlib-python** for accurate solar position calculations
- **Minute-by-minute** resolution for smooth control
- **LEDSS coordinate system**: Azimuth relative to South (0°)

## Example Workflows

### Peak Performance Testing (Local File)
1. **TMY Source**: "Local File" → Browse to `zurich_2009-2023.epw`
2. **Select day**: "Maximum Irradiance Day (Global)" for absolute peak
3. **Set output**: `./sunpaths/peak_global/`
4. **Generate**: Creates control pattern for highest GHI day of year

### Global Database Search (Map Selector)
1. **TMY Source**: "Database (Map)" → Click "Open Map Selector"
2. **Location**: Click on Zurich, Switzerland (or enter 47.38, 8.54)
3. **Radius**: 50 km → Find nearby stations
4. **Select**: "Zurich-Kloten, Switzerland (15.2 km)" from results
5. **Auto-load**: TMY file downloads and loads automatically
6. **Generate**: Create control patterns from global weather database

### Seasonal Peak Testing
1. **Load data**: Either local file or database selection
2. **Select day**: June 21 (summer solstice)
3. **Mode**: "Maximum Irradiance Day (±10 days)" 
4. **Set output**: `./sunpaths/summer_peak/`
5. **Generate**: Finds peak conditions around solstice (e.g., June 15-25)

### Remote Location Testing
1. **TMY Source**: "Database (Map)" → Open map selector
2. **Location**: Click on remote location (e.g., Antarctica research station)
3. **Radius**: 200 km (larger radius for sparse areas)
4. **Select**: Nearest available weather station
5. **Generate**: Test equipment under extreme climate conditions

## Troubleshooting

### Common Issues

**"Failed to load TMY file"**
- Ensure file is valid EPW format
- Check file permissions
- Try a different TMY file

**"Using dummy calibration data"**
- Ensure `bipv_heat_experiment_log_20250925.csv` is in the same directory
- Check file format matches expected structure

**Window doesn't appear on top (macOS)**
- Application automatically handles this
- If still hidden, check Dock or Mission Control

### Performance Notes
- Large TMY files may take 10-30 seconds to process
- Generation runs in background thread (GUI remains responsive)
- Memory usage typically <100MB

## Requirements

- **Python**: 3.8 or higher
- **Operating System**: macOS, Linux, or Windows
- **Memory**: 2GB RAM recommended
- **Storage**: 50MB for application + space for output files

## License

This application is part of the LEDSS utilities suite for solar simulation research.

## Support

For issues or questions:
1. Check the troubleshooting section above
2. Verify all dependencies are correctly installed
3. Ensure calibration data file is present and readable
