#!/usr/bin/env python3
"""
Test script for the local maximum irradiance day functionality
"""

import pandas as pd
import datetime

def test_local_max_logic():
    """Test the local maximum irradiance logic"""
    
    # Create sample TMY data
    # Simulate a year of data with some peaks
    dates = pd.date_range(start='2000-01-01', end='2000-12-31', freq='D')
    
    data = []
    for date in dates:
        # Create some realistic GHI patterns
        # Higher in summer, lower in winter
        base_ghi = 500 + 300 * np.cos(2 * np.pi * (date.dayofyear - 172) / 365)  # Peak around June 21
        
        # Add some random variation and create specific peaks
        if date.month == 6 and date.day == 18:  # Peak near summer solstice
            ghi = 950  # Very high
        elif date.month == 12 and date.day == 15:  # Clear winter day
            ghi = 400  # High for winter
        elif date.month == 3 and date.day == 23:  # Clear spring day
            ghi = 750  # High for spring
        else:
            ghi = max(0, base_ghi + np.random.normal(0, 50))
        
        data.append({
            'month': date.month,
            'day': date.day,
            'ghi': ghi
        })
    
    tmy_data = pd.DataFrame(data)
    
    # Test cases
    test_cases = [
        {
            'name': 'Summer Solstice Local Max',
            'target_month': 6,
            'target_day': 21,
            'expected_day': 18,  # We set June 18 to be the peak
            'description': 'Should find June 18 as peak near June 21'
        },
        {
            'name': 'Winter Solstice Local Max', 
            'target_month': 12,
            'target_day': 21,
            'expected_day': 15,  # We set December 15 to be the peak
            'description': 'Should find December 15 as peak near December 21'
        },
        {
            'name': 'Spring Equinox Local Max',
            'target_month': 3,
            'target_day': 20,
            'expected_day': 23,  # We set March 23 to be the peak
            'description': 'Should find March 23 as peak near March 20'
        }
    ]
    
    print("Testing Local Maximum Irradiance Day Logic")
    print("=" * 50)
    
    for test in test_cases:
        month = test['target_month']
        day = test['target_day']
        
        print(f"\n{test['name']}")
        print(f"Target: {month:02d}-{day:02d}")
        print(f"Description: {test['description']}")
        
        # Create target date
        try:
            target_date = datetime.date(2000, month, day)
        except ValueError:
            target_date = datetime.date(2000, month, min(day, 28))
        
        # Create date range ±10 days
        start_date = target_date - datetime.timedelta(days=10)
        end_date = target_date + datetime.timedelta(days=10)
        
        print(f"Search range: {start_date.month:02d}-{start_date.day:02d} to {end_date.month:02d}-{end_date.day:02d}")
        
        # Filter TMY data for the date range (handling year boundaries)
        if start_date.year == end_date.year:
            # Simple case: no year boundary crossing
            mask = ((tmy_data['month'] == start_date.month) & (tmy_data['day'] >= start_date.day) |
                   (tmy_data['month'] > start_date.month)) & \
                   ((tmy_data['month'] == end_date.month) & (tmy_data['day'] <= end_date.day) |
                   (tmy_data['month'] < end_date.month))
        else:
            # Year boundary crossing
            mask = ((tmy_data['month'] == start_date.month) & (tmy_data['day'] >= start_date.day)) | \
                   (tmy_data['month'] > start_date.month) | \
                   ((tmy_data['month'] == end_date.month) & (tmy_data['day'] <= end_date.day)) | \
                   (tmy_data['month'] < end_date.month)
        
        date_range_data = tmy_data[mask]
        
        if len(date_range_data) == 0:
            print(f"❌ ERROR: No data found in range")
            continue
        
        # Find maximum GHI day within this range
        max_ghi_day = date_range_data.iloc[date_range_data['ghi'].argmax()]
        found_month = max_ghi_day['month']
        found_day = max_ghi_day['day']
        found_ghi = max_ghi_day['ghi']
        
        print(f"Found: {found_month:02d}-{found_day:02d} (GHI: {found_ghi:.1f} W/m²)")
        
        # Check if it matches expected
        if found_day == test['expected_day']:
            print("✅ SUCCESS: Found expected peak day")
        else:
            print(f"⚠️  DIFFERENT: Expected day {test['expected_day']}, found day {found_day}")
        
        # Show some context
        print("Context (nearby days):")
        context = date_range_data.nlargest(3, 'ghi')[['month', 'day', 'ghi']]
        for _, row in context.iterrows():
            print(f"  {row['month']:02d}-{row['day']:02d}: {row['ghi']:.1f} W/m²")

if __name__ == "__main__":
    import numpy as np
    test_local_max_logic()

