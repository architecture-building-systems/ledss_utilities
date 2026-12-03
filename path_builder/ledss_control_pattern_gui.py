#!/usr/bin/env python3
"""
LEDSS Solar Simulator Control Pattern Generator
A standalone GUI application for generating LEDSS control patterns from TMY weather data
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, PhotoImage
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from mpl_toolkits.axes_grid1.inset_locator import inset_axes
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
        # self.root.iconbitmap("path_builder_logo.ico")
        img = PhotoImage(file='path_builder_logo.png')
        self.root.iconphoto(False, img)
        self.root.title("LEDSS Control Pattern Generator")
        self.root.geometry("1000x700")
        
        # Initialize variables
        self.tmy_path = tk.StringVar()
        self.output_dir = tk.StringVar()
        self.selected_month = tk.IntVar(value=6)
        self.selected_day = tk.IntVar(value=21)
        self.day_mode = tk.StringVar(value="specific")
        self.progress_var = tk.DoubleVar()
        self.status_var = tk.StringVar(value="Ready")
        
        # Manual sunpath variables
        self.start_azimuth = tk.DoubleVar(value=75.0)  # East (positive)
        self.end_azimuth = tk.DoubleVar(value=-75.0)   # West (negative)
        self.start_elevation = tk.DoubleVar(value=15.0)
        self.end_elevation = tk.DoubleVar(value=15.0)
        self.max_elevation = tk.DoubleVar(value=60.0)
        self.path_duration = tk.DoubleVar(value=8.0)  # hours
        self.start_irradiance = tk.DoubleVar(value=100.0)
        self.max_irradiance = tk.DoubleVar(value=1000.0)
        self.end_irradiance = tk.DoubleVar(value=100.0)

        # Facade orientation (compass degrees, 180 = due south)
        self.facade_azimuth = tk.DoubleVar(value=180.0)
        self.azimuth_limit = tk.DoubleVar(value=78.0)  # LEDSS travel limit, deg
        self.using_dummy_calibration = False
        
        # Data storage
        self.tmy_data = None
        self.location = None
        self.channel_values = None
        self.interpolators = None
        self.control_pattern = None
        self.climate_database = None
        self.selected_station = None
        
        # Removed plot attributes - no more embedded plotting
        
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
        
        # TMY source selection (radio buttons)
        tmy_source_frame = ttk.Frame(input_frame)
        tmy_source_frame.grid(row=0, column=1, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        tmy_source_frame.columnconfigure(2, weight=1)
        
        self.tmy_source = tk.StringVar(value="local")
        ttk.Radiobutton(tmy_source_frame, text="Local File", variable=self.tmy_source, 
                       value="local", command=self.toggle_tmy_source).grid(row=0, column=0, sticky=tk.W, padx=(0, 10))
        ttk.Radiobutton(tmy_source_frame, text="Database (Browse)", variable=self.tmy_source, 
                       value="database", command=self.toggle_tmy_source).grid(row=0, column=1, sticky=tk.W, padx=(0, 10))
        
        # Local file selection frame
        self.local_tmy_frame = ttk.Frame(tmy_source_frame)
        self.local_tmy_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(5, 0))
        self.local_tmy_frame.columnconfigure(0, weight=1)
        
        ttk.Entry(self.local_tmy_frame, textvariable=self.tmy_path, state='readonly').grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 5))
        ttk.Button(self.local_tmy_frame, text="Browse", command=self.browse_tmy_file).grid(row=0, column=1)
        
        # Database selection frame - integrated station browser
        self.database_tmy_frame = ttk.Frame(tmy_source_frame)
        self.database_tmy_frame.grid(row=2, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(5, 0))
        self.database_tmy_frame.columnconfigure(0, weight=1)
        
        # Create the integrated station browser
        self.create_integrated_station_browser()
        
        # Day selection
        day_frame = ttk.Frame(input_frame)
        day_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=10)
        
        ttk.Label(day_frame, text="Day Selection:").grid(row=0, column=0, sticky=tk.W)
        
        # Radio buttons for day selection mode
        ttk.Radiobutton(day_frame, text="Specific Day", variable=self.day_mode, 
                       value="specific", command=self.toggle_day_selection).grid(row=1, column=0, sticky=tk.W, pady=2)
        ttk.Radiobutton(day_frame, text="Maximum Irradiance Day (Global)", variable=self.day_mode, 
                       value="max_global", command=self.toggle_day_selection).grid(row=2, column=0, sticky=tk.W, pady=2)
        ttk.Radiobutton(day_frame, text="Maximum Irradiance Day (±10 days)", variable=self.day_mode, 
                       value="max_local", command=self.toggle_day_selection).grid(row=3, column=0, sticky=tk.W, pady=2)
        ttk.Radiobutton(day_frame, text="Manual Sunpath", variable=self.day_mode, 
                       value="manual", command=self.toggle_day_selection).grid(row=4, column=0, sticky=tk.W, pady=2)
        
        # Specific day controls (used for both specific day and local max)
        self.day_controls_frame = ttk.Frame(day_frame)
        self.day_controls_frame.grid(row=1, column=1, columnspan=2, sticky=(tk.W, tk.E), padx=(20, 0), pady=2)
        
        # Add explanation for local max option
        self.local_max_label = ttk.Label(day_frame, text="(Searches ±10 days around selected date)", 
                                        font=('Arial', 8), foreground='gray')
        self.local_max_label.grid(row=3, column=1, columnspan=2, sticky=tk.W, padx=(20, 0))
        
        # Manual sunpath controls
        self.manual_controls_frame = ttk.Frame(day_frame)
        self.manual_controls_frame.grid(row=4, column=1, columnspan=2, sticky=(tk.W, tk.E), padx=(20, 0), pady=5)
        self.manual_controls_frame.columnconfigure(1, weight=1)
        self.manual_controls_frame.columnconfigure(3, weight=1)
        self.manual_controls_frame.columnconfigure(5, weight=1)
        
        # Row 1: Azimuth parameters
        ttk.Label(self.manual_controls_frame, text="Start Az (E+):").grid(row=0, column=0, sticky=tk.W, padx=(0, 5))
        start_az_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.start_azimuth, width=8)
        start_az_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(0, 10))
        
        ttk.Label(self.manual_controls_frame, text="End Az (W-):").grid(row=0, column=2, sticky=tk.W, padx=(0, 5))
        end_az_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.end_azimuth, width=8)
        end_az_entry.grid(row=0, column=3, sticky=(tk.W, tk.E), padx=(0, 10))
        
        ttk.Label(self.manual_controls_frame, text="Duration (h):").grid(row=0, column=4, sticky=tk.W, padx=(0, 5))
        duration_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.path_duration, width=8)
        duration_entry.grid(row=0, column=5, sticky=(tk.W, tk.E))
        
        # Row 2: Elevation parameters
        ttk.Label(self.manual_controls_frame, text="Start El:").grid(row=1, column=0, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        start_el_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.start_elevation, width=8)
        start_el_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), padx=(0, 10), pady=(5, 0))
        
        ttk.Label(self.manual_controls_frame, text="End El:").grid(row=1, column=2, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        end_el_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.end_elevation, width=8)
        end_el_entry.grid(row=1, column=3, sticky=(tk.W, tk.E), padx=(0, 10), pady=(5, 0))
        
        ttk.Label(self.manual_controls_frame, text="Max El:").grid(row=1, column=4, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        max_el_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.max_elevation, width=8)
        max_el_entry.grid(row=1, column=5, sticky=(tk.W, tk.E), pady=(5, 0))
        
        # Row 3: Irradiance parameters
        ttk.Label(self.manual_controls_frame, text="Start GHI:").grid(row=2, column=0, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        start_ghi_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.start_irradiance, width=8)
        start_ghi_entry.grid(row=2, column=1, sticky=(tk.W, tk.E), padx=(0, 10), pady=(5, 0))
        
        ttk.Label(self.manual_controls_frame, text="Max GHI:").grid(row=2, column=2, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        max_ghi_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.max_irradiance, width=8)
        max_ghi_entry.grid(row=2, column=3, sticky=(tk.W, tk.E), padx=(0, 10), pady=(5, 0))
        
        ttk.Label(self.manual_controls_frame, text="End GHI:").grid(row=2, column=4, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        end_ghi_entry = ttk.Entry(self.manual_controls_frame, textvariable=self.end_irradiance, width=8)
        end_ghi_entry.grid(row=2, column=5, sticky=(tk.W, tk.E), pady=(5, 0))
        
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

        ttk.Label(options_frame, text="Facade azimuth (°, 180 = S):").grid(row=1, column=0, sticky=tk.W, pady=(5, 0))
        ttk.Entry(options_frame, textvariable=self.facade_azimuth, width=8).grid(row=1, column=1, sticky=tk.W, padx=(10, 0), pady=(5, 0))
        ttk.Label(options_frame, text="Azimuth limit (±°, drop beyond):").grid(row=2, column=0, sticky=tk.W, pady=(5, 0))
        ttk.Entry(options_frame, textvariable=self.azimuth_limit, width=8).grid(row=2, column=1, sticky=tk.W, padx=(10, 0), pady=(5, 0))
        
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
        
        # Plot info tab (no embedded plot)
        self.plot_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.plot_frame, text="Plot Info")
        
        # Plot info text
        self.plot_info_text = tk.Text(self.plot_frame, height=6, wrap=tk.WORD)
        plot_info_scroll = ttk.Scrollbar(self.plot_frame, orient="vertical", command=self.plot_info_text.yview)
        self.plot_info_text.configure(yscrollcommand=plot_info_scroll.set)
        self.plot_info_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        plot_info_scroll.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.plot_frame.columnconfigure(0, weight=1)
        self.plot_frame.rowconfigure(0, weight=1)
        
        # Initial message
        self.plot_info_text.insert(1.0, "Plot visualization will be saved as PNG file when control pattern is generated.\n\nNo embedded plot display to avoid GUI threading issues.")
        
        # Set initial state
        self.update_generate_button_state()
        self.toggle_day_selection()
        # Initially hide the local max explanation
        self.local_max_label.grid_remove()
        # Set initial TMY source state
        self.toggle_tmy_source()
        # Load climate database
        self.load_climate_database()
    
    # Removed plot-related methods - no more embedded plotting
    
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
    
    def toggle_tmy_source(self):
        """Toggle between local file and database TMY selection"""
        source = self.tmy_source.get()
        
        if source == "local":
            # Show local file controls, hide database controls
            self.local_tmy_frame.grid()
            self.database_tmy_frame.grid_remove()
        else:
            # Show database controls, hide local file controls
            self.local_tmy_frame.grid_remove()
            self.database_tmy_frame.grid()
            
            # Enable the integrated station browser if database is loaded
            if self.climate_database is not None:
                self.enable_station_browser()
            else:
                self.disable_station_browser()
        
        self.update_generate_button_state()
    
    def load_climate_database(self):
        """Load the climate database from CSV file"""
        try:
            db_path = Path(__file__).parent / "climate_one_building.csv"
            if db_path.exists():
                self.climate_database = pd.read_csv(db_path)
                self.status_var.set(f"Loaded {len(self.climate_database)} weather stations from database")
                
                # Update the info label if it exists
                if hasattr(self, 'db_info_label'):
                    info_text = f"Browse and select from {len(self.climate_database):,} weather stations worldwide"
                    self.db_info_label.configure(text=info_text)
                
                # Enable station browser if database source is selected
                if self.tmy_source.get() == "database":
                    self.enable_station_browser()
                    
            else:
                self.status_var.set("Climate database not found - station browser unavailable")
                self.climate_database = None
                if hasattr(self, 'db_info_label'):
                    self.db_info_label.configure(text="Climate database not found")
        except Exception as e:
            self.status_var.set(f"Error loading climate database: {str(e)}")
            self.climate_database = None
            if hasattr(self, 'db_info_label'):
                self.db_info_label.configure(text="Error loading database")
    
    def enable_station_browser(self):
        """Enable the integrated station browser"""
        if not hasattr(self, 'station_search_entry'):
            return
            
        # Enable search controls
        self.station_search_entry.configure(state='normal')
        self.clear_search_button.configure(state='normal')
        self.stations_listbox.configure(state='normal')
        self.select_station_button.configure(state='normal')
        
        # Enable example buttons
        for btn in self.example_buttons:
            btn.configure(state='normal')
        
        # Initialize with sample data
        self.station_list_data = self.climate_database.copy()
        self.current_filtered_data = self.climate_database.iloc[::20].copy()  # Show every 20th initially
        self.populate_station_list(self.current_filtered_data)
    
    def disable_station_browser(self):
        """Disable the integrated station browser"""
        if not hasattr(self, 'station_search_entry'):
            return
            
        # Disable search controls
        self.station_search_entry.configure(state='disabled')
        self.clear_search_button.configure(state='disabled')
        self.stations_listbox.configure(state='disabled')
        self.select_station_button.configure(state='disabled')
        
        # Disable example buttons
        for btn in self.example_buttons:
            btn.configure(state='disabled')
        
        # Clear the list
        self.stations_listbox.delete(0, tk.END)
        self.results_label.configure(text="Database not available")
    
    def create_integrated_station_browser(self):
        """Create the integrated weather station browser within the main window"""
        # Header info
        info_text = f"Browse and select from {len(self.climate_database):,} weather stations worldwide" if self.climate_database is not None else "Loading weather station database..."
        self.db_info_label = ttk.Label(self.database_tmy_frame, text=info_text, font=('Arial', 9, 'bold'))
        self.db_info_label.grid(row=0, column=0, columnspan=3, sticky=tk.W, pady=(0, 5))
        
        # Search interface
        search_frame = ttk.Frame(self.database_tmy_frame)
        search_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 5))
        search_frame.columnconfigure(0, weight=1)
        
        self.station_search_var = tk.StringVar()
        self.station_search_entry = ttk.Entry(search_frame, textvariable=self.station_search_var, 
                                            font=('Arial', 9), state='disabled')
        self.station_search_entry.grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 5))
        self.station_search_entry.bind('<KeyRelease>', self.filter_stations)
        self.station_search_entry.bind('<Return>', self.filter_stations)
        
        self.clear_search_button = ttk.Button(search_frame, text="Clear", 
                                            command=self.clear_search, state='disabled')
        self.clear_search_button.grid(row=0, column=1)
        
        # Search examples
        examples_frame = ttk.Frame(self.database_tmy_frame)
        examples_frame.grid(row=2, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 5))
        
        ttk.Label(examples_frame, text="Examples: ", font=('Arial', 8)).grid(row=0, column=0, sticky=tk.W)
        
        example_buttons = [
            ("Zurich", "zurich"),
            ("New York", "new york"), 
            ("Tokyo", "tokyo"),
            ("London", "london"),
            ("Sydney", "sydney")
        ]
        
        self.example_buttons = []
        for i, (display_name, search_term) in enumerate(example_buttons):
            btn = ttk.Button(examples_frame, text=display_name, state='disabled',
                           command=lambda term=search_term: self.set_search_term(term))
            btn.grid(row=0, column=i+1, padx=(2, 0), sticky=tk.W)
            self.example_buttons.append(btn)
        
        # Station list with results counter
        self.results_label = ttk.Label(self.database_tmy_frame, text="", font=('Arial', 8), foreground='gray')
        self.results_label.grid(row=3, column=0, columnspan=3, sticky=tk.W, pady=(0, 2))
        
        # Create listbox with scrollbar (compact size for integration)
        listbox_frame = ttk.Frame(self.database_tmy_frame)
        listbox_frame.grid(row=4, column=0, columnspan=3, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 5))
        listbox_frame.columnconfigure(0, weight=1)
        
        self.stations_listbox = tk.Listbox(listbox_frame, font=('Arial', 8), height=8, state='disabled')
        scrollbar = ttk.Scrollbar(listbox_frame, orient="vertical", command=self.stations_listbox.yview)
        self.stations_listbox.configure(yscrollcommand=scrollbar.set)
        
        self.stations_listbox.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        
        # Double-click to select
        self.stations_listbox.bind('<Double-Button-1>', lambda e: self.select_station_from_integrated_list())
        
        # Selection buttons and info
        button_frame = ttk.Frame(self.database_tmy_frame)
        button_frame.grid(row=5, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 5))
        
        self.select_station_button = ttk.Button(button_frame, text="Select Station", 
                                              command=self.select_station_from_integrated_list, state='disabled')
        self.select_station_button.grid(row=0, column=0, sticky=tk.W)
        
        # Selected station info
        self.selected_station_label = ttk.Label(self.database_tmy_frame, text="No station selected", 
                                              foreground='gray', font=('Arial', 9))
        self.selected_station_label.grid(row=6, column=0, columnspan=3, sticky=tk.W)
    
    def select_station_from_integrated_list(self):
        """Select a station from the integrated list"""
        selection = self.stations_listbox.curselection()
        
        if not selection:
            messagebox.showwarning("No Selection", "Please select a weather station from the list.")
            return
        
        try:
            # Get the selected station data from current filtered data
            station_data = self.current_filtered_data.iloc[selection[0]]
            
            # Create station info dict
            station_info = {
                'City/Station': station_data['City/Station'],
                'Country': station_data['Country'],
                'Latitude (N+/S-)': station_data['Latitude (N+/S-)'],
                'Longitude (E+/W-)': station_data['Longitude (E+/W-)'],
                'URL': station_data['URL']
            }
            
            # Update selection info
            station_name = f"{station_info['City/Station']}, {station_info['Country']}"
            self.selected_station_label.configure(text=f"Selected: {station_name}", foreground='black')
            
            # Store the selection
            self.selected_station = station_info
            
            # Download and load the TMY file
            self.download_and_load_tmy(station_info)
            
        except Exception as e:
            messagebox.showerror("Selection Error", f"Failed to select station:\n{str(e)}")
            self.selected_station_label.configure(text=f"Selection error: {e}", foreground='red')
    
    def populate_station_list(self, filtered_data=None):
        """Populate the station list with data"""
        self.stations_listbox.delete(0, tk.END)
        
        data = filtered_data if filtered_data is not None else self.current_filtered_data
        
        # Update results counter
        total_count = len(self.station_list_data) if hasattr(self, 'station_list_data') else 0
        shown_count = len(data)
        
        if hasattr(self, 'station_search_var') and self.station_search_var.get():
            self.results_label.configure(text=f"Showing {shown_count:,} results (searched {total_count:,} stations)")
        else:
            self.results_label.configure(text=f"Showing {shown_count:,} of {total_count:,} stations (sampled for performance)")
        
        for idx, station in data.iterrows():
            try:
                # Format: "City, Country (State) - Lat, Lon"
                state_part = f" ({station['State']})" if pd.notna(station.get('State')) and station.get('State') != '' else ""
                display_text = f"{station['City/Station']}, {station['Country']}{state_part} - {station['Latitude (N+/S-)']:.2f}°, {station['Longitude (E+/W-)']:.2f}°"
                self.stations_listbox.insert(tk.END, display_text)
            except (ValueError, TypeError):
                continue
    
    def filter_stations(self, event=None):
        """Filter stations based on search input"""
        if not hasattr(self, 'station_list_data') or self.station_list_data is None:
            return
            
        search_term = self.station_search_var.get().lower().strip()
        
        if not search_term:
            # Reset to sampled view for performance
            self.current_filtered_data = self.station_list_data.iloc[::20].copy()
            self.populate_station_list()
            return
        
        # Filter stations (search all data for comprehensive results)
        filtered = self.station_list_data[
            self.station_list_data['City/Station'].str.lower().str.contains(search_term, na=False) |
            self.station_list_data['Country'].str.lower().str.contains(search_term, na=False) |
            self.station_list_data['State'].str.lower().str.contains(search_term, na=False)
        ]
        
        # Limit results for performance (top 1000 matches)
        if len(filtered) > 1000:
            filtered = filtered.head(1000)
        
        self.current_filtered_data = filtered
        self.populate_station_list(filtered)
    
    def clear_search(self):
        """Clear the search field and reset the list"""
        self.station_search_var.set("")
        self.filter_stations()
    
    def set_search_term(self, term):
        """Set a search term and filter"""
        self.station_search_var.set(term)
        self.filter_stations()
    
    def on_station_selected(self, station_info):
        """Callback when a station is selected (legacy method for compatibility)"""
        self.selected_station = station_info
        station_name = f"{station_info['City/Station']}, {station_info['Country']}"
        self.selected_station_label.configure(text=f"Selected: {station_name}", foreground='black')
        
        # Download and load the TMY file
        self.download_and_load_tmy(station_info)
        self.update_generate_button_state()
    
    def download_and_load_tmy(self, station_info):
        """Download and load TMY file from the selected station"""
        try:
            import urllib.request
            import tempfile
            import zipfile
            
            self.status_var.set("Downloading TMY file...")
            
            # Create temporary file for download
            with tempfile.NamedTemporaryFile(suffix='.zip', delete=False) as temp_file:
                temp_zip_path = temp_file.name
            
            # Download the zip file
            urllib.request.urlretrieve(station_info['URL'], temp_zip_path)
            
            # Extract EPW file from zip
            with tempfile.TemporaryDirectory() as temp_dir:
                with zipfile.ZipFile(temp_zip_path, 'r') as zip_ref:
                    zip_ref.extractall(temp_dir)
                
                # Find the EPW file
                epw_files = list(Path(temp_dir).glob("*.epw"))
                if not epw_files:
                    raise ValueError("No EPW file found in downloaded archive")
                
                epw_path = epw_files[0]
                
                # Load the TMY data
                self.tmy_data, self.location = pvlib.iotools.read_epw(str(epw_path))
                
                # Update the tmy_path for display purposes
                self.tmy_path.set(f"Database: {station_info['City/Station']}, {station_info['Country']}")
                
                self.status_var.set(f"Loaded TMY file: {station_info['City/Station']}, {station_info['Country']}")
            
            # Clean up temporary zip file
            Path(temp_zip_path).unlink()
            
        except Exception as e:
            messagebox.showerror("Download Error", f"Failed to download TMY file:\n{str(e)}")
            self.status_var.set("Error downloading TMY file")
    
    def toggle_day_selection(self):
        """Toggle between different day selection modes"""
        mode = self.day_mode.get()
        
        if mode == "specific" or mode == "max_local" or mode == "max_global":
            # Enable day controls for TMY-based modes
            for widget in self.day_controls_frame.winfo_children():
                if isinstance(widget, ttk.Combobox):
                    widget.configure(state='readonly')
                else:
                    widget.configure(state='normal')
            
            # Show/hide day controls and manual controls
            self.day_controls_frame.grid()
            self.manual_controls_frame.grid_remove()
            
            # Show/hide the explanation label
            if mode == "max_local":
                self.local_max_label.grid()
            else:
                self.local_max_label.grid_remove()
                
        elif mode == "manual":
            # Enable manual controls, disable day controls
            self.day_controls_frame.grid_remove()
            self.manual_controls_frame.grid()
            self.local_max_label.grid_remove()
            
        else:
            # This else clause should never be reached now, but keeping for safety
            for widget in self.day_controls_frame.winfo_children():
                widget.configure(state='disabled')
            self.day_controls_frame.grid()
            self.manual_controls_frame.grid_remove()
            self.local_max_label.grid_remove()
    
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
        """Load LEDSS calibration data from experiment log"""
        try:
            # Add scripts directory to path
            script_dir = Path(__file__).parent / "scripts"
            if str(script_dir) not in sys.path:
                sys.path.insert(0, str(script_dir))
            
            # Try to import and load experiment log
            try:
                from collect_data import collect_experiment_log
                
                # Load experiment log
                exp_log_fp = collect_experiment_log()
                exp_log = pd.read_csv(exp_log_fp, skiprows=17, header=None)[[0,1]].rename(columns={0: 'Key', 1: 'Value'})
                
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
                
                self.using_dummy_calibration = False
                self.status_var.set(f"Loaded {len(self.channel_values)} calibration points")
                
            except ImportError:
                # Fallback: create dummy calibration data for testing
                self.create_dummy_calibration_data()
                self.status_var.set("Using dummy calibration data (collect_data module not available)")
                
        except Exception:
            # Create dummy data if all else fails
            self.create_dummy_calibration_data()
            self.status_var.set("Using dummy calibration data due to error")
    
    def create_dummy_calibration_data(self):
        """Create dummy calibration data for testing when real data is not available"""
        self.using_dummy_calibration = True
        # Create a grid of calibration points using binned GHI values
        irradiances = [0, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]  # 100 W/m² bins
        azimuths = [0, 15, 30, 45]
        elevations = [15, 30, 45, 60, 72]
        
        data = []
        for irr in irradiances:
            for az in azimuths:
                for el in elevations:
                    if irr < 100:
                        # Below 100 W/m², all channels are 0
                        ir_val = 0
                        ww_val = 0
                        cw_val = 0
                    else:
                        # Linear mapping scaled to new constraints
                        # Scale to use full 0-60 range at 1000 W/m²
                        scale_factor = irr / 1000.0
                        
                        # All channels scale together to achieve target irradiance
                        # Use same scaling for all channels since they work together
                        base_power = scale_factor * 60  # Scale to full range
                        ir_val = min(60, base_power * 0.5)  # IR needs half the power (2x efficiency)
                        ww_val = min(60, base_power)        # WW at full scaling
                        cw_val = min(60, base_power)        # CW at full scaling
                        
                        # Quantize to steps of 10
                        ir_val = max(0, int(np.ceil(ir_val / 10) * 10)) if ir_val >= 10 else 0
                        ww_val = max(0, int(np.ceil(ww_val / 10) * 10)) if ww_val >= 10 else 0
                        cw_val = max(0, int(np.ceil(cw_val / 10) * 10)) if cw_val >= 10 else 0
                    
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
        # Check if manual mode is selected
        if self.day_mode.get() == "manual":
            # For manual mode, only need output directory and calibration data
            if (self.output_dir.get() and self.channel_values is not None):
                self.generate_button.configure(state='normal')
            else:
                self.generate_button.configure(state='disabled')
        else:
            # Check TMY data availability based on source
            tmy_ready = False
            if self.tmy_source.get() == "local":
                tmy_ready = self.tmy_path.get() and self.tmy_data is not None
            else:  # database
                tmy_ready = self.selected_station is not None and self.tmy_data is not None
            
            if (tmy_ready and self.output_dir.get() and self.channel_values is not None):
                self.generate_button.configure(state='normal')
            else:
                self.generate_button.configure(state='disabled')
    
    def generate_pattern(self):
        """Generate the LEDSS control pattern in a separate thread"""
        if self.using_dummy_calibration:
            proceed = messagebox.askyesno(
                "Dummy calibration",
                "No calibration data was loaded (scripts/collect_data.py not found).\n\n"
                "Channel values will come from a built-in dummy table with no physical basis, "
                "so the delivered irradiance will not match the target.\n\n"
                "For calibrated patterns use generate_pattern_cli.py.\n\nContinue with dummy values?")
            if not proceed:
                return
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
            
            mode = self.day_mode.get()
            month = self.selected_month.get()
            day = self.selected_day.get()
            
            if mode == "max_global":
                # Find day with maximum irradiance globally (entire year)
                # This is like the ±10 day search but across the whole year
                max_ghi_day = self.tmy_data.iloc[self.tmy_data['ghi'].argmax()]
                day_data = self.tmy_data[(self.tmy_data['month'] == max_ghi_day['month']) & 
                                        (self.tmy_data['day'] == max_ghi_day['day'])]
                day_name = f"Max_GHI_Global_Selected_{month:02d}-{day:02d}_Found_{max_ghi_day['month']:02d}-{max_ghi_day['day']:02d}"
                
            elif mode == "max_local":
                # Find day with maximum irradiance within ±10 days of selected day
                import datetime
                
                # Create target date for the year (using 2000 as reference year)
                try:
                    target_date = datetime.date(2000, month, day)
                except ValueError:
                    # Handle invalid dates (like Feb 29 in non-leap year)
                    target_date = datetime.date(2000, month, min(day, 28))
                
                # Create date range ±10 days
                start_date = target_date - datetime.timedelta(days=10)
                end_date = target_date + datetime.timedelta(days=10)
                
                # Filter TMY data for the date range (handling year boundaries)
                if start_date.year == end_date.year:
                    # Simple case: no year boundary crossing
                    mask = ((self.tmy_data['month'] == start_date.month) & (self.tmy_data['day'] >= start_date.day) |
                           (self.tmy_data['month'] > start_date.month)) & \
                           ((self.tmy_data['month'] == end_date.month) & (self.tmy_data['day'] <= end_date.day) |
                           (self.tmy_data['month'] < end_date.month))
                else:
                    # Year boundary crossing (e.g., Dec 25 ± 10 days includes Jan dates)
                    mask = ((self.tmy_data['month'] == start_date.month) & (self.tmy_data['day'] >= start_date.day)) | \
                           (self.tmy_data['month'] > start_date.month) | \
                           ((self.tmy_data['month'] == end_date.month) & (self.tmy_data['day'] <= end_date.day)) | \
                           (self.tmy_data['month'] < end_date.month)
                
                date_range_data = self.tmy_data[mask]
                
                if len(date_range_data) == 0:
                    raise ValueError(f"No data found in ±10 days around {month:02d}-{day:02d}")
                
                # Find maximum GHI day within this range
                max_ghi_day = date_range_data.iloc[date_range_data['ghi'].argmax()]
                day_data = self.tmy_data[(self.tmy_data['month'] == max_ghi_day['month']) & 
                                        (self.tmy_data['day'] == max_ghi_day['day'])]
                day_name = f"Max_GHI_Local_{month:02d}-{day:02d}_Found_{max_ghi_day['month']:02d}-{max_ghi_day['day']:02d}"
                
            elif mode == "manual":
                # Generate manual sunpath - no TMY data needed
                control_pattern = self._generate_manual_sunpath()
                day_name = f"Manual_Sunpath_{self.start_azimuth.get():.0f}to{self.end_azimuth.get():.0f}az_{self.start_elevation.get():.0f}to{self.end_elevation.get():.0f}el"
                
                # Skip the rest of the TMY-based processing
                self.queue.put(("progress", 80))
                self.queue.put(("status", "Saving files..."))
                
                # Step 4: Save files
                output_dir = Path(self.output_dir.get())
                output_dir.mkdir(exist_ok=True)
                
                # Save main control pattern
                main_file = output_dir / f"ledss_control_pattern_{day_name}.csv"
                ledss_df = self._create_ledss_format(control_pattern)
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
                
                # Step 5: Create plot file
                plot_file = self._create_plot_file(control_pattern, day_name, output_dir)
                
                self.queue.put(("progress", 100))
                
                # Prepare results summary for manual mode
                summary = f"""Generation Complete!

Manual Sunpath Configuration:
Azimuth: {self.start_azimuth.get():.1f}° to {self.end_azimuth.get():.1f}° (LEDSS coordinates)
Elevation: {self.start_elevation.get():.1f}° to {self.end_elevation.get():.1f}° (max: {self.max_elevation.get():.1f}°)
Duration: {self.path_duration.get():.1f} hours
Irradiance: {self.start_irradiance.get():.0f} to {self.max_irradiance.get():.0f} to {self.end_irradiance.get():.0f} W/m²
Time Points: {len(control_pattern)}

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
                return
                
            else:
                # Use selected specific day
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
            # Sun in front of the facade: |sun azimuth - facade azimuth| <= 90
            facade_az = float(self.facade_azimuth.get())
            rel_az = (pos_df['azimuth'] - facade_az + 180) % 360 - 180
            # ... and within the LEDSS travel limit (minutes beyond it are dropped)
            pos_sunup = pos_df[(pos_df['elevation'] >= 0) & 
                              (rel_az.abs() <= float(self.azimuth_limit.get()))].copy()
            
            # Convert to LEDSS azimuth coordinates (east positive, relative to facade normal)
            pos_sunup['ledss_azimuth'] = rel_az[pos_sunup.index] * -1
            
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
            
            # Step 5: Create plot file (simple matplotlib file output)
            plot_file = self._create_plot_file(control_pattern, day_name, output_dir)
            
            self.queue.put(("progress", 100))
            
            # Prepare results summary
            summary = f"""Generation Complete!

Location: {self.location['city']} ({self.location['latitude']:.2f}°N, {self.location['longitude']:.2f}°E)
Day: {day_name}
Time Points: {len(control_pattern)}
GHI Range: {control_pattern['ghi'].min():.1f} - {control_pattern['ghi'].max():.1f} W/m²
Azimuth Range: {control_pattern['ledss_azimuth'].min():.1f} - {control_pattern['ledss_azimuth'].max():.1f}°
Elevation Range: {control_pattern['elevation'].min():.1f} - {control_pattern['elevation'].max():.1f}°
Facade azimuth: {facade_az:.1f}°, azimuth limit ±{float(self.azimuth_limit.get()):.0f}°
Calibration: {'DUMMY (no physical basis)' if self.using_dummy_calibration else 'loaded'}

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
            self.queue.put(("error", str(e)))
    
    def _map_sunpath_to_channels(self, pos_sunup):
        """Map sunpath data to channel values using interpolation with quantization"""
        result_df = pos_sunup.copy()
        
        # Initialize channel columns
        for channel in ['IR', 'WW', 'CW']:
            result_df[channel] = np.nan
        
        # Process each time point
        for idx, row in pos_sunup.iterrows():
            ghi = row['ghi']
            azimuth = row['ledss_azimuth']
            elevation = row['elevation']
            
            # Bin GHI to 100 W/m² levels
            ghi_binned = self._bin_ghi(ghi)
            
            # Handle zero or very low irradiance
            if ghi_binned < 100:
                for channel in ['IR', 'WW', 'CW']:
                    result_df.loc[idx, channel] = 0
                continue
            
            # Create query point with binned GHI
            query_point = np.array([[ghi_binned, azimuth, elevation]])
            
            # Interpolate each channel
            for channel in ['IR', 'WW', 'CW']:
                try:
                    value = self._interpolate_channel_value(channel, query_point)
                    # Quantize to nearest 10, enforce range constraints
                    quantized_value = self._quantize_channel_value(value)
                    result_df.loc[idx, channel] = quantized_value
                except Exception:
                    # Fallback: find nearest experimental point
                    distances = cdist(
                        [[ghi_binned, azimuth, elevation]], 
                        self.channel_values[['Irradiance', 'Azimuth', 'Elevation']].values
                    )
                    nearest_idx = np.argmin(distances)
                    fallback_value = self.channel_values.iloc[nearest_idx][channel]
                    result_df.loc[idx, channel] = self._quantize_channel_value(fallback_value)
        
        # Handle any remaining NaN values
        for channel in ['IR', 'WW', 'CW']:
            result_df[channel] = result_df[channel].fillna(0)
        
        return result_df
    
    def _generate_manual_sunpath(self):
        """Generate a manual sunpath based on user parameters"""
        # Get parameters
        start_az = self.start_azimuth.get()
        end_az = self.end_azimuth.get()
        start_el = self.start_elevation.get()
        end_el = self.end_elevation.get()
        max_el = self.max_elevation.get()
        duration_hours = self.path_duration.get()
        start_ghi = self.start_irradiance.get()
        max_ghi = self.max_irradiance.get()
        end_ghi = self.end_irradiance.get()
        
        # Validate that sun moves from East (positive) to West (negative)
        if start_az <= end_az:
            raise ValueError(f"Sun must move from East (positive, {start_az:.1f}°) to West (negative, {end_az:.1f}°). Start azimuth must be greater than end azimuth.")
        
        # Generate time points (minute resolution)
        total_minutes = int(duration_hours * 60)
        time_points = np.linspace(0, 1, total_minutes)  # Normalized time from 0 to 1
        
        # Generate azimuth path (linear interpolation)
        azimuth_path = np.linspace(start_az, end_az, total_minutes)
        
        # Generate elevation path (parabolic - starts low, peaks in middle, ends low)
        # Use quadratic function that starts at start_el, peaks at max_el, ends at end_el
        t = time_points
        # Parabolic equation: el = a*t^2 + b*t + c
        # At t=0: start_el, at t=0.5: max_el, at t=1: end_el
        # Solving: c = start_el, a + b + c = end_el, 0.25*a + 0.5*b + c = max_el
        # parabola must open downward so max_el is negative
        max_el = max_el * -1
        
        c = start_el
        a = 2 * (2 * max_el - start_el - end_el)
        b = end_el - start_el - a
        elevation_path = a * t**2 + b * t + c
        
        # Generate irradiance path (similar parabolic shape)
        # Starts at start_ghi, peaks at max_ghi, ends at end_ghi
        # parabola must open downward so max_ghi is negative
        max_ghi = max_ghi * -1
        
        c_ghi = start_ghi
        a_ghi = 2 * (2 * max_ghi - start_ghi - end_ghi)
        b_ghi = end_ghi - start_ghi - a_ghi
        ghi_path = a_ghi * t**2 + b_ghi * t + c_ghi
        
        # Ensure non-negative GHI values
        ghi_path = np.maximum(ghi_path, 0)
        
        # Create DataFrame with synthetic timestamps
        import datetime
        start_time = datetime.datetime(2024, 6, 21, 6, 0)  # Start at 6 AM on June 21
        timestamps = [start_time + datetime.timedelta(minutes=i) for i in range(total_minutes)]
        
        # Create control pattern DataFrame
        control_pattern = pd.DataFrame({
            'timestamp': timestamps,
            'ledss_azimuth': azimuth_path,
            'elevation': elevation_path,
            'ghi': ghi_path
        })
        
        # Set index to timestamps for compatibility with existing code
        control_pattern.set_index('timestamp', inplace=True)
        
        # Map to channel values using the same interpolation as TMY data
        control_pattern = self._map_sunpath_to_channels(control_pattern)
        
        return control_pattern
    
    def _interpolate_channel_value(self, channel, query_point):
        """Interpolate a single channel value with fallback methods"""
        # Try linear interpolation first
        result = self.interpolators[channel]['linear'](query_point)
        
        # If linear fails (NaN), use nearest neighbor
        if np.isnan(result):
            result = self.interpolators[channel]['nearest'](query_point)
        
        # Ensure result is within LEDSS hardware bounds (0-60)
        result = np.clip(result, 0, 60)
        
        return result
    
    def _bin_ghi(self, ghi):
        """Bin GHI values to 100 W/m² levels"""
        if ghi < 50:  # Below 50 W/m² rounds to 0
            return 0
        else:
            # Round to nearest 100 W/m²
            return round(ghi / 100) * 100
    
    def _quantize_channel_value(self, value):
        """Quantize channel values to steps of 10 with proper range constraints"""
        if value < 10:
            return 0  # Below 10 = no power
        else:
            # Round up to nearest 10, cap at 60
            if len(value)==1:
                value = value[0]
            quantized = min(60, int(np.ceil(value / 10) * 10))
            return quantized
    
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
    
    def _create_plot_file(self, control_pattern, day_name, output_dir):
        """Create and save the visualization plot as a file (no GUI embedding)"""
        import matplotlib
        matplotlib.use('Agg')  # Use non-interactive backend
        import matplotlib.pyplot as plt
        
        # Create a fresh figure for file output only
        fig, ax = plt.subplots(figsize=(12, 8))
        
        # Prepare output dataframe
        output_df = control_pattern[['ledss_azimuth', 'elevation', 'IR', 'WW', 'CW', 'ghi']].copy()
        output_df.columns = ['x_position', 'y_position', 'IR', 'WW', 'CW', 'ghi']
        
        # Bin GHI values for discrete colorbar (same as processing)
        output_df['ghi_binned'] = output_df['ghi'].apply(self._bin_ghi)
        
        # Define discrete color levels (100 W/m² bins)
        ghi_levels = [0, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
        
        # Main scatter plot with discrete GHI levels
        cax = ax.scatter(
            x=output_df['x_position'], y=output_df['y_position'], 
            c=output_df['ghi_binned'], cmap='inferno', 
            vmin=0, vmax=1000, zorder=10, s=30
        )
        
        ax.set_ylim(0, 105)
        ax.set_ylabel('Elevation (° from Horizon)')
        ax.set_yticks([0, 10, 20, 30, 40, 50, 60, 70, 80, 90])
        ax.set_xlim(-91, 95)
        ax.set_xlabel('Azimuth (° from South, 90=East, 0=South, -90=West)')
        
        # Add discrete colorbar
        axins = inset_axes(ax,
                            width="40%",  # width: 5% of parent_bbox width
                            height="5%",  # height: 50%
                            loc="lower left",
                            bbox_to_anchor=(0.02, 0.9, 1, 1),
                            bbox_transform=ax.transAxes,
                            borderpad=0,
                        )
        colorbar = fig.colorbar(cax, cax=axins, 
                               orientation='horizontal', shrink=0.6,
                               ticks=ghi_levels, format='%d',
                               )
        colorbar.ax.set_title('GHI (W/m²)', fontsize=12)

        
        # Create a second y-axis for the grouped bar plot
        ax2 = ax.twinx()
        ax.set_zorder(2)
        ax2.set_zorder(1)
        ax.patch.set_visible(False)
        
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
            ax2.bar(x - bar_width, grouped['IR'], width=bar_width, label='IR', color='tab:red', alpha=0.8, zorder=1)
            ax2.bar(x, grouped['WW'], width=bar_width, label='WW', color='tab:orange', alpha=0.8, zorder=1)
            ax2.bar(x + bar_width, grouped['CW'], width=bar_width, label='CW', color='tab:blue', alpha=0.8, zorder=1)
            
            ax2.set_ylabel('Channel Value')
            ax2.set_ylim(0, 70)
            ax2.set_yticks([0, 10, 20, 30, 40, 50, 60])
            ax2.legend(loc='upper right', title='Channel', ncols=3, frameon=False)
        
        ax2.set_axisbelow(True)
        fig.tight_layout()
        if self.location is None:   
            title = f"Manual Sunpath"
        else:
            title = f"{self.location['city']}, {self.location['latitude']:.2f}°N, {self.location['longitude']:.2f}°E, {day_name}"
        ax.set_title(title, loc='left')
        
        # Save plot (no bbox_inches='tight' issues since we don't need to preserve the figure)
        plot_file = output_dir / f"ledss_control_pattern_{day_name}_plot.png"
        fig.savefig(plot_file, dpi=300, bbox_inches='tight')
        
        # Clean up
        plt.close(fig)
        
        return plot_file
    
    def clear_results(self):
        """Clear the results display"""
        self.summary_text.delete(1.0, tk.END)
        self.plot_info_text.delete(1.0, tk.END)
        self.plot_info_text.insert(1.0, "Plot visualization will be saved as PNG file when control pattern is generated.\n\nNo embedded plot display to avoid GUI threading issues.")
        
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
                    self.plot_info_text.delete(1.0, tk.END)
                    self.plot_info_text.insert(1.0, "Plot file generated successfully!\n\nCheck the output directory for the high-resolution PNG visualization.")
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
