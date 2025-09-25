#!/usr/bin/env python3
"""
LEDSS Solar Simulator Control Pattern Generator
A standalone GUI application for generating LEDSS control patterns from TMY weather data
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator
from scipy.spatial.distance import cdist
import pvlib
import sys
from pathlib import Path
import threading
import queue

class LEDSSControlPatternGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("LEDSS Control Pattern Generator")
        self.root.geometry("1000x700")
        
        # Bring window to front on macOS
        self.root.lift()
        self.root.attributes('-topmost', True)
        self.root.after_idle(lambda: self.root.attributes('-topmost', False))
        
        # Initialize variables
        self.tmy_path = tk.StringVar()
        self.output_dir = tk.StringVar()
        self.selected_month = tk.IntVar(value=6)
        self.selected_day = tk.IntVar(value=21)
        self.use_max_irradiance = tk.BooleanVar(value=False)
        self.progress_var = tk.DoubleVar()
        self.status_var = tk.StringVar(value="Ready")
        
        # Data storage
        self.tmy_data = None
        self.location = None
        self.channel_values = None
        self.interpolators = None
        self.control_pattern = None
        
        # Plot attributes
        self.fig = None
        self.ax = None
        self.canvas = None
        self.colorbar = None
        
        # Queue for thread communication
        self.queue = queue.Queue()
        
        # Create GUI
        self.create_widgets()
        self.load_calibration_data()
        
        # Start queue checking
        self.root.after(100, self.check_queue)
    
    def create_widgets(self):
        # Main container
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        
        # Title
        title_label = ttk.Label(main_frame, text="LEDSS Control Pattern Generator", 
                               font=('Arial', 16, 'bold'))
        title_label.grid(row=0, column=0, columnspan=3, pady=(0, 20))
        
        # Input section
        input_frame = ttk.LabelFrame(main_frame, text="Input Configuration", padding="10")
        input_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 10))
        input_frame.columnconfigure(1, weight=1)
        
        # TMY file selection
        ttk.Label(input_frame, text="TMY Weather File:").grid(row=0, column=0, sticky=tk.W, pady=5)
        tmy_frame = ttk.Frame(input_frame)
        tmy_frame.grid(row=0, column=1, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        tmy_frame.columnconfigure(0, weight=1)
        
        ttk.Entry(tmy_frame, textvariable=self.tmy_path, state='readonly').grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 5))
        ttk.Button(tmy_frame, text="Browse", command=self.browse_tmy_file).grid(row=0, column=1)
        
        # Day selection
        day_frame = ttk.Frame(input_frame)
        day_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=10)
        
        ttk.Label(day_frame, text="Day Selection:").grid(row=0, column=0, sticky=tk.W)
        
        # Radio buttons for day selection mode
        ttk.Radiobutton(day_frame, text="Specific Day", variable=self.use_max_irradiance, 
                       value=False, command=self.toggle_day_selection).grid(row=1, column=0, sticky=tk.W, pady=2)
        ttk.Radiobutton(day_frame, text="Maximum Irradiance Day", variable=self.use_max_irradiance, 
                       value=True, command=self.toggle_day_selection).grid(row=2, column=0, sticky=tk.W, pady=2)
        
        # Specific day controls
        self.day_controls_frame = ttk.Frame(day_frame)
        self.day_controls_frame.grid(row=1, column=1, columnspan=2, sticky=(tk.W, tk.E), padx=(20, 0), pady=2)
        
        ttk.Label(self.day_controls_frame, text="Month:").grid(row=0, column=0, sticky=tk.W, padx=(0, 5))
        month_combo = ttk.Combobox(self.day_controls_frame, textvariable=self.selected_month, 
                                  values=list(range(1, 13)), width=5, state='readonly')
        month_combo.grid(row=0, column=1, padx=(0, 10))
        month_combo.bind('<<ComboboxSelected>>', self.update_day_range)
        
        ttk.Label(self.day_controls_frame, text="Day:").grid(row=0, column=2, sticky=tk.W, padx=(0, 5))
        self.day_combo = ttk.Combobox(self.day_controls_frame, textvariable=self.selected_day, 
                                     values=list(range(1, 32)), width=5, state='readonly')
        self.day_combo.grid(row=0, column=3)
        
        # Output directory selection
        ttk.Label(input_frame, text="Output Directory:").grid(row=2, column=0, sticky=tk.W, pady=5)
        output_frame = ttk.Frame(input_frame)
        output_frame.grid(row=2, column=1, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        output_frame.columnconfigure(0, weight=1)
        
        ttk.Entry(output_frame, textvariable=self.output_dir, state='readonly').grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 5))
        ttk.Button(output_frame, text="Browse", command=self.browse_output_dir).grid(row=0, column=1)
        
        # Generation options
        options_frame = ttk.LabelFrame(main_frame, text="Generation Options", padding="10")
        options_frame.grid(row=2, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 10))
        
        # Speed-up factors
        ttk.Label(options_frame, text="Generate speed-up files:").grid(row=0, column=0, sticky=tk.W)
        ttk.Label(options_frame, text="2X, 3X, 4X, 5X, 10X", font=('Arial', 9)).grid(row=0, column=1, sticky=tk.W, padx=(10, 0))
        
        # Control buttons
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=3, column=0, columnspan=3, pady=10)
        
        self.generate_button = ttk.Button(button_frame, text="Generate Control Pattern", 
                                         command=self.generate_pattern, state='disabled')
        self.generate_button.pack(side=tk.LEFT, padx=(0, 10))
        
        ttk.Button(button_frame, text="Clear Results", command=self.clear_results).pack(side=tk.LEFT)
        
        # Progress bar and status
        progress_frame = ttk.Frame(main_frame)
        progress_frame.grid(row=4, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(10, 0))
        progress_frame.columnconfigure(0, weight=1)
        
        self.progress_bar = ttk.Progressbar(progress_frame, variable=self.progress_var, maximum=100)
        self.progress_bar.grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 10))
        
        ttk.Label(progress_frame, textvariable=self.status_var).grid(row=0, column=1)
        
        # Results area
        results_frame = ttk.LabelFrame(main_frame, text="Results", padding="10")
        results_frame.grid(row=5, column=0, columnspan=3, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(10, 0))
        results_frame.columnconfigure(0, weight=1)
        results_frame.rowconfigure(0, weight=1)
        main_frame.rowconfigure(5, weight=1)
        
        # Results notebook
        self.results_notebook = ttk.Notebook(results_frame)
        self.results_notebook.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Summary tab
        self.summary_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.summary_frame, text="Summary")
        
        self.summary_text = tk.Text(self.summary_frame, height=6, wrap=tk.WORD)
        summary_scroll = ttk.Scrollbar(self.summary_frame, orient="vertical", command=self.summary_text.yview)
        self.summary_text.configure(yscrollcommand=summary_scroll.set)
        self.summary_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        summary_scroll.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.summary_frame.columnconfigure(0, weight=1)
        self.summary_frame.rowconfigure(0, weight=1)
        
        # Plot tab
        self.plot_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.plot_frame, text="Visualization")
        
        # Initialize with empty plot
        self.create_empty_plot()
        
        # Set initial state
        self.update_generate_button_state()
        self.toggle_day_selection()
    
    def create_empty_plot(self):
        """Create an empty matplotlib plot"""
        self.fig, self.ax = plt.subplots(figsize=(8, 5))
        self.ax.text(0.5, 0.5, 'No data to display', ha='center', va='center', transform=self.ax.transAxes)
        self.ax.set_title('LEDSS Control Pattern Visualization')
        
        self.canvas = FigureCanvasTkAgg(self.fig, self.plot_frame)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
    
    def browse_tmy_file(self):
        """Browse for TMY weather file"""
        filename = filedialog.askopenfilename(
            title="Select TMY Weather File",
            filetypes=[("EPW files", "*.epw"), ("All files", "*.*")]
        )
        if filename:
            self.tmy_path.set(filename)
            self.load_tmy_file()
            self.update_generate_button_state()
    
    def browse_output_dir(self):
        """Browse for output directory"""
        directory = filedialog.askdirectory(title="Select Output Directory")
        if directory:
            self.output_dir.set(directory)
            self.update_generate_button_state()
    
    def toggle_day_selection(self):
        """Toggle between specific day and maximum irradiance day selection"""
        if self.use_max_irradiance.get():
            # Disable day controls for max irradiance mode
            for widget in self.day_controls_frame.winfo_children():
                widget.configure(state='disabled')
        else:
            # Enable day controls for specific day mode
            for widget in self.day_controls_frame.winfo_children():
                if isinstance(widget, ttk.Combobox):
                    widget.configure(state='readonly')
                else:
                    widget.configure(state='normal')
    
    def update_day_range(self, event=None):  # event parameter needed for callback
        """Update day range based on selected month"""
        month = self.selected_month.get()
        # Simple day range - doesn't account for leap years
        days_in_month = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        max_day = days_in_month[month - 1] if 1 <= month <= 12 else 31
        
        self.day_combo['values'] = list(range(1, max_day + 1))
        if self.selected_day.get() > max_day:
            self.selected_day.set(max_day)
    
    def load_tmy_file(self):
        """Load TMY weather file"""
        try:
            self.status_var.set("Loading TMY file...")
            self.tmy_data, self.location = pvlib.iotools.read_epw(self.tmy_path.get())
            self.status_var.set(f"Loaded TMY file: {self.location['city']}")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load TMY file:\n{str(e)}")
            self.status_var.set("Error loading TMY file")
            self.tmy_data = None
            self.location = None
    
    def load_calibration_data(self):
        """Load LEDSS calibration data from local experiment log file"""
        try:
            # Load local experiment log file
            local_log_file = Path(__file__).parent / "bipv_heat_experiment_log_20250925.csv"
            
            if local_log_file.exists():
                # Load experiment log from local file
                exp_log = pd.read_csv(local_log_file, skiprows=17, header=None)[[0,1]].rename(columns={0: 'Key', 1: 'Value'})
                
                # Process experiment log into dictionary
                exp_log_dict = {}
                num_rows_per_exp = 12
                for i in range(0, len(exp_log), num_rows_per_exp):
                    group = exp_log.iloc[i:i+num_rows_per_exp]
                    exp_code_row = group[group['Key'].str.contains('Experiment code', na=False)]
                    if not exp_code_row.empty:
                        exp_code = exp_code_row['Value'].values[0]
                        entry = group.set_index('Key')['Value'].to_dict()
                        try: 
                            entry['Irradiance'] = int(entry['Experiment code'].split('_')[2].split('-')[1])
                            entry['Azimuth'] = int(entry['Experiment code'].split('_')[4].split('-')[1])
                            entry['Elevation'] = int(entry['Experiment code'].split('_')[5].split('-')[1])
                            exp_log_dict[exp_code] = entry
                        except (IndexError, KeyError, ValueError):
                            continue
                
                # Convert to DataFrame and clean
                self.channel_values = pd.DataFrame(exp_log_dict).transpose()[['Irradiance', 'Azimuth', 'Elevation', 'IR', 'WW', 'CW']].reset_index(drop=True)
                
                # Convert channel values to numeric
                for col in ['IR', 'WW', 'CW']:
                    self.channel_values[col] = pd.to_numeric(self.channel_values[col], errors='coerce')
                
                # Remove any rows with NaN values
                self.channel_values = self.channel_values.dropna()
                
                # Create interpolators
                self.create_interpolators()
                
                self.status_var.set(f"Loaded {len(self.channel_values)} calibration points from local file")
                
            else:
                # Local file not found, use dummy data
                self.create_dummy_calibration_data()
                self.status_var.set(f"Using dummy calibration data (local file not found: {local_log_file})")
                
        except Exception:
            # Create dummy data if all else fails
            self.create_dummy_calibration_data()
            self.status_var.set("Using dummy calibration data due to error")
    
    def create_dummy_calibration_data(self):
        """Create dummy calibration data for testing when real data is not available"""
        # Create a grid of calibration points
        irradiances = [0, 250, 500, 750, 1000]
        azimuths = [0, 15, 30, 45]
        elevations = [15, 30, 45, 60, 72]
        
        data = []
        for irr in irradiances:
            for az in azimuths:
                for el in elevations:
                    # Simple linear mapping for dummy data
                    ir_val = min(35, irr * 0.035)
                    ww_val = min(61, irr * 0.061)
                    cw_val = min(61, irr * 0.061)
                    
                    data.append({
                        'Irradiance': irr,
                        'Azimuth': az,
                        'Elevation': el,
                        'IR': ir_val,
                        'WW': ww_val,
                        'CW': cw_val
                    })
        
        self.channel_values = pd.DataFrame(data)
        self.create_interpolators()
    
    def create_interpolators(self):
        """Create interpolation functions for each channel"""
        if self.channel_values is None or len(self.channel_values) == 0:
            return
        
        # Prepare input points (irradiance, azimuth, elevation)
        points = self.channel_values[['Irradiance', 'Azimuth', 'Elevation']].values
        
        self.interpolators = {}
        
        for channel in ['IR', 'WW', 'CW']:
            values = self.channel_values[channel].values
            
            # Create multiple interpolators for robustness
            linear_interp = LinearNDInterpolator(points, values, fill_value=np.nan)
            nearest_interp = NearestNDInterpolator(points, values)
            
            self.interpolators[channel] = {
                'linear': linear_interp,
                'nearest': nearest_interp,
                'values_range': (values.min(), values.max())
            }
    
    def update_generate_button_state(self):
        """Update the state of the generate button based on inputs"""
        if (self.tmy_path.get() and self.output_dir.get() and 
            self.tmy_data is not None and self.channel_values is not None):
            self.generate_button.configure(state='normal')
        else:
            self.generate_button.configure(state='disabled')
    
    def generate_pattern(self):
        """Generate the LEDSS control pattern in a separate thread"""
        # Disable the generate button during processing
        self.generate_button.configure(state='disabled')
        self.progress_var.set(0)
        self.status_var.set("Starting generation...")
        
        # Start generation in separate thread
        thread = threading.Thread(target=self._generate_pattern_thread)
        thread.daemon = True
        thread.start()
    
    def _generate_pattern_thread(self):
        """Generate pattern in separate thread"""
        try:
            # Step 1: Prepare sunpath data
            self.queue.put(("progress", 10))
            self.queue.put(("status", "Calculating solar positions..."))
            
            if self.use_max_irradiance.get():
                # Find day with maximum irradiance
                max_ghi_day = self.tmy_data.iloc[self.tmy_data['ghi'].argmax()]
                day_data = self.tmy_data[(self.tmy_data['month'] == max_ghi_day['month']) & 
                                        (self.tmy_data['day'] == max_ghi_day['day'])]
                day_name = f"Max_GHI_Day_{max_ghi_day['month']:02d}-{max_ghi_day['day']:02d}"
            else:
                # Use selected specific day
                month = self.selected_month.get()
                day = self.selected_day.get()
                day_data = self.tmy_data[(self.tmy_data['month'] == month) & (self.tmy_data['day'] == day)]
                day_name = f"{month:02d}-{day:02d}"
            
            if len(day_data) == 0:
                raise ValueError("No data found for selected day")
            
            # Get minute-by-minute times
            times = pd.date_range(start=day_data.index[0], end=day_data.index[-1], freq="min")
            
            # Calculate solar positions
            pos_df = pvlib.solarposition.get_solarposition(times, self.location['latitude'], self.location['longitude'])
            
            self.queue.put(("progress", 20))
            self.queue.put(("status", "Processing irradiance data..."))
            
            # Get GHI data and interpolate to minute frequency
            ghi_series = day_data['ghi']
            ghi_on_sunup = ghi_series.reindex(pos_df.index, method=None)
            ghi_on_sunup = ghi_on_sunup.interpolate(method='time').fillna(0)
            pos_df['ghi'] = ghi_on_sunup
            
            # Filter for LEDSS operational range
            pos_sunup = pos_df[(pos_df['elevation'] >= 0) & 
                              (pos_df['azimuth'] >= 90) & 
                              (pos_df['azimuth'] <= 270)].copy()
            
            # Convert to LEDSS azimuth coordinates
            pos_sunup['ledss_azimuth'] = (pos_sunup['azimuth'] - 180) * -1
            
            self.queue.put(("progress", 40))
            self.queue.put(("status", "Mapping to channel values..."))
            
            # Step 2: Map to channel values
            control_pattern = self._map_sunpath_to_channels(pos_sunup)
            
            self.queue.put(("progress", 60))
            self.queue.put(("status", "Creating LEDSS format..."))
            
            # Step 3: Create LEDSS format
            ledss_df = self._create_ledss_format(control_pattern)
            
            self.queue.put(("progress", 80))
            self.queue.put(("status", "Saving files..."))
            
            # Step 4: Save files
            output_dir = Path(self.output_dir.get())
            output_dir.mkdir(exist_ok=True)
            
            # Save main control pattern
            main_file = output_dir / f"ledss_control_pattern_{day_name}.csv"
            ledss_df.to_csv(main_file, sep=';', index=False, header=False)
            
            # Save speed-up versions
            speed_up_files = []
            for factor in [2, 3, 4, 5, 10]:
                speed_file = output_dir / f"ledss_control_pattern_{day_name}_{factor}X.csv"
                ledss_df.iloc[::factor].to_csv(speed_file, sep=';', index=False, header=False)
                speed_up_files.append(speed_file.name)
            
            # Save with timestamps for reference
            timestamp_file = output_dir / f"ledss_control_pattern_{day_name}_with_timestamps.csv"
            control_pattern[['ghi', 'ledss_azimuth', 'elevation', 'IR', 'WW', 'CW']].to_csv(timestamp_file)
            
            self.queue.put(("progress", 90))
            self.queue.put(("status", "Creating visualization..."))
            
            # Step 5: Create and save plot
            plot_file = self._create_and_save_plot(control_pattern, day_name, output_dir)
            
            self.queue.put(("progress", 100))
            
            # Prepare results summary
            summary = f"""Generation Complete!

Location: {self.location['city']} ({self.location['latitude']:.2f}°N, {self.location['longitude']:.2f}°E)
Day: {day_name}
Time Points: {len(control_pattern)}
GHI Range: {control_pattern['ghi'].min():.1f} - {control_pattern['ghi'].max():.1f} W/m²
Azimuth Range: {control_pattern['ledss_azimuth'].min():.1f} - {control_pattern['ledss_azimuth'].max():.1f}°
Elevation Range: {control_pattern['elevation'].min():.1f} - {control_pattern['elevation'].max():.1f}°

Files Generated:
• {main_file.name} (Main control pattern)
• {', '.join(speed_up_files)} (Speed-up versions)
• {timestamp_file.name} (With timestamps)
• {plot_file.name} (Visualization)

Output Directory: {output_dir}
"""
            
            # Store results for display
            self.control_pattern = control_pattern
            
            self.queue.put(("complete", summary))
            
        except Exception as e:
            import traceback
            error_msg = f"{str(e)}\n\nFull traceback:\n{traceback.format_exc()}"
            self.queue.put(("error", error_msg))
    
    def _map_sunpath_to_channels(self, pos_sunup):
        """Map sunpath data to channel values using interpolation"""
        result_df = pos_sunup.copy()
        
        # Initialize channel columns
        for channel in ['IR', 'WW', 'CW']:
            result_df[channel] = np.nan
        
        # Process each time point
        for idx, row in pos_sunup.iterrows():
            ghi = row['ghi']
            azimuth = row['ledss_azimuth']
            elevation = row['elevation']
            
            # Handle zero or very low irradiance
            if ghi < 10:
                for channel in ['IR', 'WW', 'CW']:
                    result_df.loc[idx, channel] = 0
                continue
            
            # Create query point
            query_point = np.array([[ghi, azimuth, elevation]])
            
            # Interpolate each channel
            for channel in ['IR', 'WW', 'CW']:
                try:
                    value = self._interpolate_channel_value(channel, query_point)
                    result_df.loc[idx, channel] = value
                except Exception:
                    # Fallback: find nearest experimental point
                    distances = cdist(
                        [[ghi, azimuth, elevation]], 
                        self.channel_values[['Irradiance', 'Azimuth', 'Elevation']].values
                    )
                    nearest_idx = np.argmin(distances)
                    result_df.loc[idx, channel] = self.channel_values.iloc[nearest_idx][channel]
        
        # Handle any remaining NaN values
        for channel in ['IR', 'WW', 'CW']:
            result_df[channel] = result_df[channel].fillna(0)
        
        return result_df
    
    def _interpolate_channel_value(self, channel, query_point):
        """Interpolate a single channel value with fallback methods"""
        # Try linear interpolation first
        result = self.interpolators[channel]['linear'](query_point)
        
        # If linear fails (NaN), use nearest neighbor
        if np.isnan(result):
            result = self.interpolators[channel]['nearest'](query_point)
        
        # Ensure result is within reasonable bounds
        _, max_val = self.interpolators[channel]['values_range']
        result = np.clip(result, 0, max_val * 1.1)  # Allow 10% extrapolation
        
        return result
    
    def _create_ledss_format(self, control_pattern):
        """Create LEDSS format CSV with 108 columns"""
        # Prepare the base dataframe
        base_df = control_pattern[['ledss_azimuth', 'elevation', 'IR', 'WW', 'CW']].copy()
        
        # Round values to appropriate precision
        base_df['x_position'] = base_df['ledss_azimuth'].round(2)
        base_df['y_position'] = base_df['elevation'].round(2)
        base_df['IR_value'] = base_df['IR'].round(0).astype(int).clip(lower=0)
        base_df['WW_value'] = base_df['WW'].round(0).astype(int).clip(lower=0)
        base_df['CW_value'] = base_df['CW'].round(0).astype(int).clip(lower=0)
        
        # Create the LEDSS format dataframe
        ledss_data = {}
        
        # Add minute column (0-based index for each minute)
        ledss_data['minute'] = range(len(base_df))
        
        # Add position columns
        ledss_data['x_position'] = base_df['x_position'].values
        ledss_data['y_position'] = base_df['y_position'].values
        
        # Add 35 IR columns (IR_1 through IR_35)
        for i in range(1, 36):
            ledss_data[f'IR_{i}'] = base_df['IR_value'].values
        
        # Add 35 CW columns (CW_1 through CW_35)  
        for i in range(1, 36):
            ledss_data[f'CW_{i}'] = base_df['CW_value'].values
        
        # Add 35 WW columns (WW_1 through WW_35)
        for i in range(1, 36):
            ledss_data[f'WW_{i}'] = base_df['WW_value'].values
        
        return pd.DataFrame(ledss_data)
    
    def _create_and_save_plot(self, control_pattern, day_name, output_dir):
        """Create and save the visualization plot"""
        # Ensure we have a figure and axis
        if self.fig is None or self.ax is None:
            self.create_empty_plot()
        
        # Clear the existing plot
        self.ax.clear()
        
        # Prepare output dataframe
        output_df = control_pattern[['ledss_azimuth', 'elevation', 'IR', 'WW', 'CW', 'ghi']].copy()
        output_df.columns = ['x_position', 'y_position', 'IR', 'WW', 'CW', 'ghi']
        
        # Main scatter plot (GHI vs azimuth/elevation)
        cax = self.ax.scatter(
            x=output_df['x_position'], y=output_df['y_position'], 
            c=output_df['ghi'], cmap='inferno', vmin=0, vmax=1000,
            zorder=10
        )
        
        self.ax.set_ylim(0, 95)
        self.ax.set_ylabel('Elevation (° from Horizon)')
        self.ax.set_xlim(-91, 95)
        self.ax.set_xlabel('Azimuth (° from South, 90=East, 0=South, -90=West)')
        
        # Add colorbar
        if hasattr(self, 'colorbar') and self.colorbar is not None:
            self.colorbar.remove()
        self.colorbar = self.fig.colorbar(cax, ax=self.ax, label='GHI (W/m²)', orientation='horizontal', shrink=0.5)
        
        # Create a second y-axis for the grouped bar plot
        ax2 = self.ax.twinx()
        self.ax.set_zorder(2)
        ax2.set_zorder(1)
        self.ax.patch.set_visible(False)
        
        # Prepare data: group by azimuth bins (every 5 degrees)
        d = 5
        az_bins = np.arange(-90, 91, d)
        output_df['az_bin'] = pd.cut(output_df['x_position'], bins=az_bins, labels=az_bins[:-1] + 5)
        grouped = output_df.groupby('az_bin', observed=True)[['IR', 'WW', 'CW']].mean().dropna()
        
        if not grouped.empty:
            # Bar positions and width
            bar_width = 1.5
            az_bin_centers = grouped.index.astype(float)
            x = np.array(az_bin_centers)
            
            # Plot grouped bars for each channel
            ax2.bar(x - bar_width, grouped['IR'], width=bar_width, label='IR', color='tab:red', alpha=1, zorder=1)
            ax2.bar(x, grouped['WW'], width=bar_width, label='WW', color='tab:orange', alpha=1, zorder=1)
            ax2.bar(x + bar_width, grouped['CW'], width=bar_width, label='CW', color='tab:blue', alpha=1, zorder=1)
            
            ax2.set_ylabel('Channel Value')
            ax2.set_ylim(0, max(grouped[['IR','WW','CW']].max()) * 1.2)
            ax2.legend(loc='upper right', title='Channel', ncols=3, frameon=False)
        
        ax2.set_axisbelow(True)
        self.fig.tight_layout()
        
        title = f"{self.location['city']}, {self.location['latitude']:.2f}°N, {self.location['longitude']:.2f}°E, {day_name}"
        self.ax.set_title(title, loc='left')
        
        # Save plot
        plot_file = output_dir / f"ledss_control_pattern_{day_name}_plot.png"
        self.fig.savefig(plot_file, dpi=300, bbox_inches='tight')
        
        # Update canvas
        try:
            if self.canvas is not None:
                self.canvas.draw()
        except Exception as e:
            print(f"Warning: Could not update canvas: {e}")
        
        return plot_file
    
    def clear_results(self):
        """Clear the results display"""
        self.summary_text.delete(1.0, tk.END)
        self.ax.clear()
        self.ax.text(0.5, 0.5, 'No data to display', ha='center', va='center', transform=self.ax.transAxes)
        self.ax.set_title('LEDSS Control Pattern Visualization')
        self.canvas.draw()
        self.control_pattern = None
        self.status_var.set("Results cleared")
    
    def check_queue(self):
        """Check for messages from the worker thread"""
        try:
            while True:
                message_type, data = self.queue.get_nowait()
                
                if message_type == "progress":
                    self.progress_var.set(data)
                elif message_type == "status":
                    self.status_var.set(data)
                elif message_type == "complete":
                    self.summary_text.delete(1.0, tk.END)
                    self.summary_text.insert(1.0, data)
                    self.status_var.set("Generation completed successfully!")
                    self.generate_button.configure(state='normal')
                elif message_type == "error":
                    messagebox.showerror("Generation Error", f"Failed to generate control pattern:\n{data}")
                    self.status_var.set("Generation failed")
                    self.generate_button.configure(state='normal')
                    self.progress_var.set(0)
                    
        except queue.Empty:
            pass
        
        # Schedule next check
        self.root.after(100, self.check_queue)

def main():
    root = tk.Tk()
    LEDSSControlPatternGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()
