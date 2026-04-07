#!/usr/bin/env python3
"""
Test script for the map selector functionality
"""

import pandas as pd
import math
from pathlib import Path

def test_climate_database_loading():
    """Test loading the climate database"""
    print("Testing Climate Database Loading...")
    print("=" * 50)
    
    db_path = Path(__file__).parent / "climate_one_building.csv"
    
    if not db_path.exists():
        print(f"❌ ERROR: Climate database not found at {db_path}")
        return False
    
    try:
        climate_db = pd.read_csv(db_path)
        print(f"✅ SUCCESS: Loaded {len(climate_db)} weather stations")
        
        # Show some sample data
        print("\nSample stations:")
        sample = climate_db.head(3)
        for _, station in sample.iterrows():
            print(f"  • {station['City/Station']}, {station['Country']} "
                  f"({station['Latitude (N+/S-)']:.2f}, {station['Longitude (E+/W-)']:.2f})")
        
        return climate_db
        
    except Exception as e:
        print(f"❌ ERROR: Failed to load database: {e}")
        return False

def test_haversine_distance():
    """Test the distance calculation function"""
    print("\nTesting Haversine Distance Calculation...")
    print("=" * 50)
    
    def haversine_distance(lat1, lon1, lat2, lon2):
        """Calculate the great circle distance between two points on Earth"""
        R = 6371  # Earth's radius in kilometers
        
        lat1_rad = math.radians(lat1)
        lat2_rad = math.radians(lat2)
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        
        a = (math.sin(dlat/2)**2 + 
             math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon/2)**2)
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
        
        return R * c
    
    # Test known distances
    test_cases = [
        {
            'name': 'Zurich to Bern',
            'lat1': 47.3769, 'lon1': 8.5417,  # Zurich
            'lat2': 46.9481, 'lon2': 7.4474,  # Bern
            'expected': 94,  # Approximately 94 km
            'tolerance': 5
        },
        {
            'name': 'New York to Philadelphia',
            'lat1': 40.7128, 'lon1': -74.0060,  # NYC
            'lat2': 39.9526, 'lon2': -75.1652,  # Philadelphia
            'expected': 130,  # Approximately 130 km
            'tolerance': 10
        }
    ]
    
    for test in test_cases:
        distance = haversine_distance(test['lat1'], test['lon1'], test['lat2'], test['lon2'])
        expected = test['expected']
        tolerance = test['tolerance']
        
        print(f"{test['name']}: {distance:.1f} km (expected ~{expected} km)")
        
        if abs(distance - expected) <= tolerance:
            print("  ✅ PASS: Distance within expected range")
        else:
            print(f"  ❌ FAIL: Distance outside expected range (±{tolerance} km)")
    
    return haversine_distance

def test_nearby_search(climate_db, haversine_func):
    """Test searching for nearby weather stations"""
    print("\nTesting Nearby Station Search...")
    print("=" * 50)
    
    # Test locations
    test_locations = [
        {'name': 'Zurich', 'lat': 47.3769, 'lon': 8.5417, 'radius': 50},
        {'name': 'New York', 'lat': 40.7128, 'lon': -74.0060, 'radius': 100},
        {'name': 'Tokyo', 'lat': 35.6762, 'lon': 139.6503, 'radius': 75}
    ]
    
    for location in test_locations:
        lat, lon = location['lat'], location['lon']
        radius_km = location['radius']
        
        print(f"\nSearching near {location['name']} ({lat}, {lon}) within {radius_km} km:")
        
        # Find nearby stations
        nearby = []
        for _, station in climate_db.iterrows():
            station_lat = station['Latitude (N+/S-)']
            station_lon = station['Longitude (E+/W-)']
            
            distance = haversine_func(lat, lon, station_lat, station_lon)
            
            if distance <= radius_km:
                station_dict = station.to_dict()
                station_dict['distance'] = distance
                nearby.append(station_dict)
        
        # Sort by distance
        nearby.sort(key=lambda x: x['distance'])
        
        print(f"  Found {len(nearby)} stations within {radius_km} km")
        
        # Show top 5 nearest
        for i, station in enumerate(nearby[:5]):
            print(f"  {i+1}. {station['City/Station']}, {station['Country']} "
                  f"({station['distance']:.1f} km)")
        
        if len(nearby) == 0:
            print("  ⚠️  No stations found - may need to increase radius")
        else:
            print(f"  ✅ SUCCESS: Found nearby stations")

def test_station_data_integrity():
    """Test the integrity of station data"""
    print("\nTesting Station Data Integrity...")
    print("=" * 50)
    
    climate_db = pd.read_csv(Path(__file__).parent / "climate_one_building.csv")
    
    # Check required columns
    required_columns = ['Country', 'State', 'City/Station', 'WMO', 'Source Data',
                       'Latitude (N+/S-)', 'Longitude (E+/W-)', 'Time Zone (GMT +/-)',
                       'Elevation (m)', 'URL']
    
    missing_columns = [col for col in required_columns if col not in climate_db.columns]
    
    if missing_columns:
        print(f"❌ ERROR: Missing columns: {missing_columns}")
        return False
    else:
        print("✅ SUCCESS: All required columns present")
    
    # Check for missing coordinates
    missing_coords = climate_db[climate_db[['Latitude (N+/S-)', 'Longitude (E+/W-)']].isna().any(axis=1)]
    print(f"Stations with missing coordinates: {len(missing_coords)}")
    
    # Check coordinate ranges
    invalid_lat = climate_db[(climate_db['Latitude (N+/S-)'] < -90) | (climate_db['Latitude (N+/S-)'] > 90)]
    invalid_lon = climate_db[(climate_db['Longitude (E+/W-)'] < -180) | (climate_db['Longitude (E+/W-)'] > 180)]
    
    print(f"Stations with invalid latitude: {len(invalid_lat)}")
    print(f"Stations with invalid longitude: {len(invalid_lon)}")
    
    # Show geographic distribution
    print("\nGeographic Distribution:")
    countries = climate_db['Country'].value_counts().head(10)
    for country, count in countries.items():
        print(f"  {country}: {count} stations")
    
    print(f"\nTotal unique countries: {climate_db['Country'].nunique()}")
    
    return True

def main():
    """Run all tests"""
    print("LEDSS Map Selector Test Suite")
    print("=" * 60)
    
    # Test 1: Database loading
    climate_db = test_climate_database_loading()
    if not climate_db is False:
        
        # Test 2: Distance calculation
        haversine_func = test_haversine_distance()
        
        # Test 3: Nearby search
        test_nearby_search(climate_db, haversine_func)
        
        # Test 4: Data integrity
        test_station_data_integrity()
        
        print("\n" + "=" * 60)
        print("🎉 All tests completed!")
        print("\nThe map selector should be ready to use.")
        print("Run the main GUI application and try the 'Database (Map)' option.")
    
    else:
        print("\n❌ Cannot proceed with other tests - database loading failed")

if __name__ == "__main__":
    main()

