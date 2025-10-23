from flask import Flask, render_template, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from openai import OpenAI
from datetime import datetime
import json
import os
from dotenv import load_dotenv
from flask_migrate import Migrate

# ------------------ LOAD ENV ------------------
load_dotenv()
openai = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# ------------------ INIT APP ------------------
app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///fitness.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)
migrate = Migrate(app, db)

# ------------------ MODELS ------------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    weight = db.Column(db.Float)  
    height = db.Column(db.Float)  


class Plan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    goal = db.Column(db.String(50))
    fitness_level = db.Column(db.String(50))
    workout_days = db.Column(db.Integer)
    plan_json = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Progress(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    day = db.Column(db.String(50))
    status = db.Column(db.String(20))  # completed / pending

# ------------------ ROUTES ------------------
@app.route('/')
def home():
    return render_template('index.html')


# ---------------- SIGNUP ----------------
@app.route('/signup', methods=['POST'])
def signup():
    try:
        data = request.get_json()
        # Check all required fields
        if not data or not data.get('name') or not data.get('email') or not data.get('password'):
            return jsonify({'status':'fail','message':'All fields are required'})
        
        if User.query.filter_by(email=data['email']).first():
            return jsonify({'status':'fail', 'message':'User already exists'})

        new_user = User(
            name=data['name'],
            email=data['email'],
            password=data['password'],
            weight=data.get('weight'),
            height=data.get('height')
        )
        db.session.add(new_user)
        db.session.commit()
        return jsonify({'status':'success', 'message':'Signup successful!'})
    except Exception as e:
        return jsonify({'status':'fail', 'message':str(e)})


# ---------------- LOGIN ----------------
@app.route('/login', methods=['POST'])
def login():
    try:
        data = request.get_json()
        print("Login data received:", data)  # <-- DEBUG: prints incoming JSON

        # Validation
        if not data or not data.get('email') or not data.get('password'):
            return jsonify({'status':'fail', 'message':'Email and password are required'})

        user = User.query.filter_by(email=data['email'], password=data['password']).first()
        if user:
            return jsonify({'status':'success', 'user_id': user.id})
        else:
            return jsonify({'status':'fail', 'message':'Invalid credentials'})

    except Exception as e:
        import traceback
        traceback.print_exc()  # prints full error in terminal
        return jsonify({'status':'fail', 'message':str(e)})


# ------------- AI PLAN GENERATION ----------------
@app.route('/generate-plan', methods=['POST'])
def generate_plan():
    data = request.get_json()
    user_id = data.get('user_id')
    goal = data.get('goal')
    level = data.get('fitness_level')
    days = int(data.get('workout_days', 3))
    weight = float(data.get('weight', 70))   # default 70 kg if not provided
    height = float(data.get('height', 170))  # default 170 cm if not provided

    # Calculate BMI
    bmi = weight / ((height / 100) ** 2)

    # Suggested calories (simple formula)
    if goal.lower() == "lose weight":
        calories = int(22 * weight * 24 / 1.1)
    elif goal.lower() == "gain muscle":
        calories = int(28 * weight * 24)
    else:
        calories = int(24 * weight * 24)

    # AI prompt for dynamic plan
    prompt = f"""
    Generate a unique {days}-day fitness plan for a user.
    Goal: {goal}
    Fitness Level: {level}
    Weight: {weight}kg, Height: {height}cm, BMI: {round(bmi,1)}
    Include:
      - Different exercises for each day (do not repeat)
      - Target muscles
      - Reps/Sets
      - Meal plan (Breakfast, Lunch, Dinner, Snacks), vary each day
      - Motivation tip (unique)
      - Body type focus
    Return valid JSON only, for example:
    {{
      "workout_plan": {{"Day 1": {{"exercises":["Push Ups","Squats"], "target_muscles":["Chest","Legs"], "reps_sets":["3x12","3x15"]}}}},
      "meal_plan": {{"Breakfast":"Oats","Lunch":"Chicken Salad","Dinner":"Grilled Fish"}},
      "motivation":"Stay consistent!",
      "body_type_focus":"General Fitness"
    }}
    """

    try:
        completion = openai.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content":"You are a helpful fitness planner."},
                {"role": "user", "content": prompt}
            ]
        )
        plan_text = completion.choices[0].message.content
        plan = json.loads(plan_text)
    except Exception as e:
        # fallback plan if AI fails (still dynamic using Python random)
        import random
        exercises_list = [["Push Ups","Squats","Plank"], ["Lunges","Burpees","Sit Ups"], ["Jumping Jacks","Crunches","Mountain Climbers"]]
        plan = {
            "workout_plan": {f"Day {i+1}": {
                "exercises": random.choice(exercises_list),
                "target_muscles": ["Chest","Legs","Core"],
                "reps_sets": ["3x12","3x15","3x30s"]
            } for i in range(days)},
            "meal_plan": {
                "Breakfast": random.choice(["Oats","Eggs","Smoothie"]),
                "Lunch": random.choice(["Chicken Salad","Paneer Curry","Grilled Fish"]),
                "Dinner": random.choice(["Vegetable Stir Fry","Fish Curry","Chicken Soup"]),
                "Snacks": random.choice(["Nuts","Fruit","Yogurt"])
            },
            "motivation": random.choice([
                "Push your limits today!",
                "Consistency is key!",
                "Every day is a step forward!"
            ]),
            "body_type_focus": "General Fitness"
        }

    # Add BMI and suggested calories
    plan['bmi'] = round(bmi,1)
    plan['calories'] = calories

    # Save to DB
    new_plan = Plan(user_id=user_id, goal=goal, fitness_level=level, workout_days=days, plan_json=json.dumps(plan))
    db.session.add(new_plan)
    db.session.commit()

    return jsonify({'plan': plan})


# ------------- HISTORY ----------------
@app.route('/history/<int:user_id>')
def history(user_id):
    user_plans = Plan.query.filter_by(user_id=user_id).all()
    all_progress = Progress.query.filter_by(user_id=user_id).all()
    
    progress_dict = {p.day: p.status for p in all_progress}  # map "Day 1-Push Ups": "completed"
    
    history_list = []
    for p in user_plans:
        plan_data = json.loads(p.plan_json)
        # attach progress info
        workout_plan = {}
        for day, day_plan in plan_data.get("workout_plan", {}).items():
            exercises = []
            for i, ex in enumerate(day_plan.get("exercises", [])):
                ex_status = progress_dict.get(f"{day}-{ex}", "pending")
                exercises.append({
                    "name": ex,
                    "target_muscle": day_plan.get("target_muscles", [])[i] if day_plan.get("target_muscles") else "",
                    "reps_sets": day_plan.get("reps_sets", [])[i] if day_plan.get("reps_sets") else "",
                    "status": ex_status
                })
            workout_plan[day] = exercises
        plan_data["workout_plan"] = workout_plan
        history_list.append({
            "created_at": p.created_at.strftime('%Y-%m-%d %H:%M'),
            "plan": plan_data
        })

    return jsonify({'history': history_list})

# ------------- PROGRESS ----------------
@app.route('/progress', methods=['POST'])
def save_progress():
    data = request.get_json()
    user_id = data.get('user_id')
    day_exercise = data.get('day')  # now format: "Day 1-Push Ups"
    status = data.get('status')

    prog = Progress.query.filter_by(user_id=user_id, day=day_exercise).first()
    if prog:
        prog.status = status
    else:
        prog = Progress(user_id=user_id, day=day_exercise, status=status)
        db.session.add(prog)
    db.session.commit()
    return jsonify({'message':'Progress updated!'})


@app.route("/update_progress", methods=["POST"])
def update_progress():
    data = request.get_json()
    user_id = data.get("user_id")
    day = data.get("day")
    exercise = data.get("exercise")
    status = data.get("status")

    if not user_id or not day or not exercise:
        return jsonify({"success": False, "message": "Missing required data"})

    # If you store progress in-memory (dictionary)
    if user_id in progress:
        for p in progress[user_id]:
            if p["day"] == day and p["exercise"] == exercise:
                p["status"] = status
                break
    else:
        progress[user_id] = [{"day": day, "exercise": exercise, "status": status}]

    return jsonify({"success": True})


# ------------------ RUN ------------------
if __name__ == '__main__':
    with app.app_context():
        db.create_all()   # recreates tables
    app.run(debug=True, port=5000)
