from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_session import Session
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LinearRegression
import mysql.connector
from mysql.connector import Error
from datetime import datetime
from datetime import timedelta
import joblib
import os

app = Flask(__name__)
app.config['SESSION_TYPE'] = 'filesystem'
Session(app)

# MySQL database connection function
def get_db_connection():
    try:
        connection = mysql.connector.connect(
            host='localhost',
            database='smart_scheduler',
            user='root',
            password='11111111'
        )
        return connection
    except Error as e:
        print(f"Error: {e}")
        return None

# Load dataset for energy consumption
df = pd.read_csv('mysql_user_1.csv')
df['date'] = pd.to_datetime(df['date'], errors='coerce')
df.dropna(inplace=True)

# Normalize column names and create additional features
df.columns = [col.capitalize() for col in df.columns]
df['Month'] = df['Date'].dt.month
df['Weekday'] = df['Date'].dt.weekday
df['DayOfMonth'] = df['Date'].dt.day

# Define Indian household peak/off-peak hours
PEAK_COST_PER_KWH = 7
OFF_PEAK_COST_PER_KWH = 5
PEAK_HOURS = list(range(6, 11)) + list(range(18, 22))  # Typical morning and evening peak hours
OFF_PEAK_HOURS = [hour for hour in range(24) if hour not in PEAK_HOURS]

# Prepare features and labels for training
X = df[['Hour', 'Month', 'Weekday', 'DayOfMonth']]
y = df['Total_consumption']

# Model training or loading
# Define the path to save/load the model
model_path = 'D:/mca/project/indian_household_energy_model.pkl'

# Model training or loading
try:
    model = joblib.load(model_path)
    print("Model loaded successfully from:", model_path)
except FileNotFoundError:
    print("Model not found at the specified path. Training a new model...")
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    model = LinearRegression()
    model.fit(X_train, y_train)
    joblib.dump(model, model_path)
    print(f"Model trained and saved at: {model_path}")

# Function to scale down predictions for more realistic costs
SCALING_FACTOR = 0.03  # Adjust this factor to reduce the predicted consumption and costs

def predict_future_cost():
    today = datetime.now()

    # Generate data for the next 24 hours
    next_day_data = pd.DataFrame({
        'Hour': range(24),
        'Month': [today.month] * 24,
        'Weekday': [(today.weekday() + 1) % 7] * 24,  # Next day's weekday
        'DayOfMonth': [today.day + 1] * 24
    })

    # Scale predictions (assuming model.predict() gives values in kWh)
    next_day_consumption = model.predict(next_day_data) * SCALING_FACTOR  # Apply scaling factor

    # Calculate next day's costs
    day_peak_consumption = sum(next_day_consumption[hour] for hour in PEAK_HOURS)
    day_off_peak_consumption = sum(next_day_consumption[hour] for hour in OFF_PEAK_HOURS)
    day_cost = (day_peak_consumption * PEAK_COST_PER_KWH) + (day_off_peak_consumption * OFF_PEAK_COST_PER_KWH)

    # Generate data for the next month
    next_month = (today.month % 12) + 1
    next_year = today.year + (1 if next_month == 1 else 0)

    days_in_next_month = pd.date_range(
        start=f"{next_year}-{next_month:02d}-01",
        end=f"{next_year}-{(next_month % 12) + 1:02d}-01",
        freq='D',
        inclusive='left'
    )

    month_data = pd.DataFrame({
        'Hour': list(range(24)) * len(days_in_next_month),
        'Month': [next_month] * (24 * len(days_in_next_month)),
        'Weekday': [d.weekday() for d in days_in_next_month for _ in range(24)],
        'DayOfMonth': [d.day for d in days_in_next_month for _ in range(24)]
    })

    # Scale predictions (assuming model.predict() gives values in kWh)
    month_consumption = model.predict(month_data) * SCALING_FACTOR  # Apply scaling factor

    # Calculate next month's costs
    month_peak_consumption = sum(
        sum(month_consumption[i * 24 + hour] for hour in PEAK_HOURS)
        for i in range(len(days_in_next_month))
    )
    month_off_peak_consumption = sum(
        sum(month_consumption[i * 24 + hour] for hour in OFF_PEAK_HOURS)
        for i in range(len(days_in_next_month))
    )
    month_cost = (month_peak_consumption * PEAK_COST_PER_KWH) + (month_off_peak_consumption * OFF_PEAK_COST_PER_KWH)

    return round(day_cost, 2), round(month_cost, 2)


# Model training or retraining
try:
    model = joblib.load(model_path)
    print("Model loaded successfully from:", model_path)
except FileNotFoundError:
    print("Model not found at the specified path. Training a new model...")
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    
    # Apply scaling to training data for reduced consumption
    y_train_scaled = y_train * SCALING_FACTOR
    model = LinearRegression()
    model.fit(X_train, y_train_scaled)
    joblib.dump(model, model_path)
    print(f"Model trained and saved at: {model_path}")

# User login and session management
@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        connection = get_db_connection()
        if connection:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT * FROM users WHERE username=%s AND password=%s", (username, password))
            user = cursor.fetchone()
            cursor.close()
            connection.close()

            if user:
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                return redirect(url_for("dashboard"))
            else:
                return render_template("login.html", error="Invalid username or password")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# Dashboard for authenticated users
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]
    
    # Fetch user-specific data from the database
    connection = get_db_connection()
    
    if connection:
        cursor = connection.cursor(dictionary=True)
        
        # Query to get data for the logged-in user (by user_id)
        cursor.execute("SELECT * FROM user_data WHERE user_id=%s", (user_id,))
        user_data = cursor.fetchall()
        
        cursor.close()
        connection.close()

        # Check if the user data exists
        if not user_data:
            return f"No data found for user with ID {user_id}."

        # Load the corresponding CSV file for the user (if needed)
        user_csv_path = f"D:/mca/project/mysql_user_{user_id}.csv"
        if os.path.exists(user_csv_path):
            # Read the user's CSV data for further processing
            df = pd.read_csv(user_csv_path)
            df['date'] = pd.to_datetime(df['date'], errors='coerce')
            df.dropna(inplace=True)
            df.columns = [col.capitalize() for col in df.columns]  # Normalize column names
            df['Month'] = df['Date'].dt.month
            df['Weekday'] = df['Date'].dt.weekday
            df['DayOfMonth'] = df['Date'].dt.day

            # Prepare features and labels for prediction
            X = df[['Hour', 'Month', 'Weekday', 'DayOfMonth']]
            y = df['Total_consumption']

            # Scaling factor to adjust values to match expected consumption
            SCALING_FACTOR = 0.064
            total_energy = df['Total_consumption'].sum() * SCALING_FACTOR
            avg_energy = total_energy / len(df) if len(df) > 0 else 0
            
            # Generate and save the model for the user if not already created
            user_model_path = f"D:/mca/project/models/user_{user_id}_model.pkl"
            
            if not os.path.exists(user_model_path):
                # If model doesn't exist, train a new one
                model = LinearRegression()
                model.fit(X, y)
                joblib.dump(model, user_model_path)  # Save the model for the user

            # Load the user-specific model
            model = joblib.load(user_model_path)

            # Predict future costs for the user
            def predict_user_costs(model, user_data):
                # Generate data for the next 24 hours based on the user's last data
                today = datetime.now()
                next_day_data = pd.DataFrame({
                    'Hour': range(24),
                    'Month': [today.month] * 24,
                    'Weekday': [(today.weekday() + 1) % 7] * 24,  # Next day's weekday
                    'DayOfMonth': [today.day + 1] * 24
                })

                # Scale predictions (assuming model.predict() gives values in kWh)
                next_day_consumption = model.predict(next_day_data) * SCALING_FACTOR  # Apply scaling factor

                # Calculate next day's costs
                day_peak_consumption = sum(next_day_consumption[hour] for hour in PEAK_HOURS)
                day_off_peak_consumption = sum(next_day_consumption[hour] for hour in OFF_PEAK_HOURS)
                day_cost = (day_peak_consumption * PEAK_COST_PER_KWH) + (day_off_peak_consumption * OFF_PEAK_COST_PER_KWH)

                # Generate data for the next month
                next_month = (today.month % 12) + 1
                next_year = today.year + (1 if next_month == 1 else 0)

                days_in_next_month = pd.date_range(
                    start=f"{next_year}-{next_month:02d}-01",
                    end=f"{next_year}-{(next_month % 12) + 1:02d}-01",
                    freq='D',
                    inclusive='left'
                )

                month_data = pd.DataFrame({
                    'Hour': list(range(24)) * len(days_in_next_month),
                    'Month': [next_month] * (24 * len(days_in_next_month)),
                    'Weekday': [d.weekday() for d in days_in_next_month for _ in range(24)],
                    'DayOfMonth': [d.day for d in days_in_next_month for _ in range(24)]
                })

                # Scale predictions (assuming model.predict() gives values in kWh)
                month_consumption = model.predict(month_data) * SCALING_FACTOR  # Apply scaling factor

                # Calculate next month's costs
                month_peak_consumption = sum(
                    sum(month_consumption[i * 24 + hour] for hour in PEAK_HOURS)
                    for i in range(len(days_in_next_month))
                )
                month_off_peak_consumption = sum(
                    sum(month_consumption[i * 24 + hour] for hour in OFF_PEAK_HOURS)
                    for i in range(len(days_in_next_month))
                )
                month_cost = (month_peak_consumption * PEAK_COST_PER_KWH) + (month_off_peak_consumption * OFF_PEAK_COST_PER_KWH)

                return round(day_cost, 2), round(month_cost, 2)

            day_cost, month_cost = predict_user_costs(model, user_data)

            return render_template(
                "dashboard.html",
                username=session["username"],
                total_energy=round(total_energy, 2),
                avg_energy=round(avg_energy, 2),
                user_data=user_data,
                day_cost=day_cost,
                month_cost=month_cost
            )
        else:
            return f"CSV file not found for user with ID {user_id}. Please check the file path or upload the correct data."
    else:
        return "Database connection error."

# Scheduling for appliances
@app.route("/scheduling", methods=["GET", "POST"])
def scheduling():
    if "user_id" not in session:
        return redirect(url_for("login"))

    user_id = session["user_id"]
    connection = get_db_connection()

    # Handle scheduling form submission
    if request.method == "POST":
        appliance = request.form["appliance"]
        start_time_str = request.form["start_time"]
        end_time_str = request.form["end_time"] if request.form["end_time"] else None  # Check for None

        # The start_time and end_time are already in HH:MM format (time input)
        start_time = start_time_str  # Keep full HH:MM format
        end_time = end_time_str if end_time_str else None

        if appliance and start_time and end_time:
            cursor = connection.cursor()
            cursor.execute(
                "INSERT INTO scheduled_devices (user_id, appliance, start_time, end_time) VALUES (%s, %s, %s, %s)",
                (user_id, appliance, start_time, end_time),
            )
            connection.commit()
            cursor.close()
            flash("Device scheduled successfully!", "success")
        else:
            flash("Please ensure that all fields are filled in properly.", "danger")

    # Fetch scheduled devices
    scheduled_devices = []
    if connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT * FROM scheduled_devices WHERE user_id=%s", (user_id,))
        scheduled_devices = cursor.fetchall()
        cursor.close()

    # Convert start_time and end_time to HH:MM format
    for device in scheduled_devices:
        if isinstance(device['start_time'], timedelta):
            # Convert timedelta to hours and minutes (HH:MM)
            hours, remainder = divmod(device['start_time'].seconds, 3600)
            minutes, _ = divmod(remainder, 60)
            device['start_time'] = f"{hours:02d}:{minutes:02d}"

        if isinstance(device['end_time'], timedelta):
            # Convert timedelta to hours and minutes (HH:MM) if it's a timedelta object
            hours, remainder = divmod(device['end_time'].seconds, 3600)
            minutes, _ = divmod(remainder, 60)
            device['end_time'] = f"{hours:02d}:{minutes:02d}"
    
        if device['end_time'] is None:
            device['end_time'] = "Not scheduled"  # Or use any default value

        # Ensure times are displayed correctly
        if device['end_time'] != "Not scheduled":
            device['end_time'] = device['end_time']

    # Dynamically fetch appliance names
    appliances = []
    if connection:
        cursor = connection.cursor(dictionary=True)

        # Query to fetch column names from user_data table
        cursor.execute("SHOW COLUMNS FROM user_data")
        columns = cursor.fetchall()

        # Metadata columns to ignore
        metadata_columns = ["id", "user_id", "date", "hour", "total_consumption"]

        # Extract only appliance columns
        appliance_columns = [
            col["Field"] for col in columns if col["Field"] not in metadata_columns
        ]

        # Filter appliances that have non-zero consumption for the logged-in user
        query = f"SELECT DISTINCT {', '.join(appliance_columns)} FROM user_data WHERE user_id = %s"
        cursor.execute(query, (user_id,))
        rows = cursor.fetchall()

        # Check which appliances have non-zero data for this user
        for appliance in appliance_columns:
            if any(row.get(appliance, 0) > 0 for row in rows):  # Use .get to avoid KeyError
                appliances.append(appliance.replace("_", " ").capitalize())

        cursor.close()

    # Predict peak and off-peak hours for the current day
    today = datetime.now()
    day_data = pd.DataFrame({
        "Hour": range(24),
        "Month": [today.month] * 24,
        "Weekday": [today.weekday()] * 24,
        "DayOfMonth": [today.day] * 24,
    })
    predicted_consumption = model.predict(day_data) * SCALING_FACTOR

    # Calculate predicted costs for each hour
    hour_costs = [
        (
            hour,
            predicted_consumption[hour]
            * (PEAK_COST_PER_KWH if hour in PEAK_HOURS else OFF_PEAK_COST_PER_KWH),
        )
        for hour in range(24)
    ]

    # Identify suggested slots (lowest-cost hours)
    suggested_slots = sorted(hour_costs, key=lambda x: x[1])[:5]  # Top 5 cheapest slots

    connection.close()

    # Render the scheduling page
    return render_template(
        "scheduling.html",
        username=session["username"],
        appliances=appliances,  # Pass dynamic appliances list
        scheduled_devices=scheduled_devices,
        peak_hours=PEAK_HOURS,
        off_peak_hours=OFF_PEAK_HOURS,
        suggested_slots=suggested_slots,
    )

def get_appliances_for_user(user_id):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT * FROM scheduled_devices WHERE user_id = %s", (user_id,))
    appliances = cursor.fetchall()
    connection.close()
    return appliances

def get_appliance_list(user_id, connection):
    appliances = []
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SHOW COLUMNS FROM user_data")
    columns = cursor.fetchall()
    metadata_columns = ["id", "user_id", "date", "hour", "total_consumption"]
    appliance_columns = [col["Field"] for col in columns if col["Field"] not in metadata_columns]

    query = f"SELECT DISTINCT {', '.join(appliance_columns)} FROM user_data WHERE user_id = %s"
    cursor.execute(query, (user_id,))
    rows = cursor.fetchall()

    for appliance in appliance_columns:
        if any(row.get(appliance, 0) > 0 for row in rows):
            appliances.append(appliance.replace("_", " ").capitalize())
    cursor.close()

    return appliances

@app.route("/edit_schedule/<int:schedule_id>", methods=["GET", "POST"])
def edit_schedule(schedule_id):
    if "user_id" not in session:
        return redirect(url_for("login"))
    
    user_id = session["user_id"]
    connection = get_db_connection()
    
    # Fetch the scheduled device to edit
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT * FROM scheduled_devices WHERE id = %s AND user_id = %s", (schedule_id, user_id))
    device = cursor.fetchone()

    if not device:
        flash("Device not found.", "danger")
        return redirect(url_for("scheduling"))

    # Handle form submission for editing schedule
    if request.method == "POST":
        appliance = request.form["appliance"]
        start_time_str = request.form["start_time"]
        end_time_str = request.form["end_time"] if request.form["end_time"] else None
        
        # Update the schedule in the database
        cursor.execute("""
            UPDATE scheduled_devices 
            SET appliance = %s, start_time = %s, end_time = %s
            WHERE id = %s AND user_id = %s
        """, (appliance, start_time_str, end_time_str, schedule_id, user_id))
        connection.commit()
        cursor.close()
        
        flash("Schedule updated successfully.", "success")
        return redirect(url_for("scheduling"))
    
    # If GET request, render the form with the existing values
    appliances = get_appliances_for_user(user_id)  # A function to fetch appliances for the user
    connection.close()
    
    return render_template(
        "edit_schedule.html",
        device=device,
        appliances=appliances
    )

@app.route("/delete_schedule/<int:schedule_id>", methods=["POST"])
def delete_schedule(schedule_id):
    if "user_id" not in session:
        return redirect(url_for("login"))
    
    user_id = session["user_id"]
    connection = get_db_connection()

    # Delete the schedule from the database
    cursor = connection.cursor()
    cursor.execute("DELETE FROM scheduled_devices WHERE id = %s AND user_id = %s", (schedule_id, user_id))
    connection.commit()
    cursor.close()
    
    flash("Schedule deleted successfully.", "success")
    return redirect(url_for("scheduling"))

@app.route("/energy_analytics")
def energy_analytics():
    if "user_id" not in session:
        return redirect(url_for("login"))

    return render_template("energy_analytics.html")

@app.route("/about_us")
def about_us():
    if "user_id" not in session:
        return redirect(url_for("login"))

    return render_template("about_us.html")

@app.route("/announcements")
def announcements():
    if "user_id" not in session:
        return redirect(url_for("login"))

    return render_template("announcements.html")

if __name__ == "__main__":
    app.run(debug=True)