from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory
import cv2
import os
from PIL import Image
from werkzeug.utils import secure_filename



app = Flask(__name__)
app.secret_key = 'mysecretkey123'
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

if not os.path.exists('uploads'):
    os.makedirs('uploads')

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_image_hash(image_path):
    try:
        img = Image.open(image_path)
        img = img.resize((8, 8))
        img = img.convert('L')
        pixels = list(img.getdata())
        avg = sum(pixels) / len(pixels)
        bits = ''.join(['1' if p > avg else '0' for p in pixels])
        return int(bits, 2)
    except:
        return None

def detect_faces(image_path):
    try:
        img = cv2.imread(image_path)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        faces = face_cascade.detectMultiScale(gray, 1.1, 4)
        return len(faces), faces
    except:
        return 0, []



def extract_face_features(image_path):
    """Extract face region and create hash for comparison"""
    try:
        img = cv2.imread(image_path)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        faces = face_cascade.detectMultiScale(gray, 1.1, 4)
        
        face_hashes = []
        for (x, y, w, h) in faces:
            # Extract face region
            face_img = gray[y:y+h, x:x+w]
            # Resize to standard size
            face_img = cv2.resize(face_img, (64, 64))
            # Create hash
            avg = face_img.mean()
            face_hash = ''.join(['1' if pixel > avg else '0' for pixel in face_img.flatten()])
            face_hashes.append(int(face_hash, 2))
        
        return face_hashes
    except:
        return []

def compare_face_similarity(hash1, hash2, threshold=15):
    """Compare two face hashes - lower threshold = more strict"""
    if hash1 is None or hash2 is None:
        return False
    distance = bin(hash1 ^ hash2).count('1')
    return distance <= threshold

@app.route('/')
def index():
    files = os.listdir(app.config['UPLOAD_FOLDER'])
    images = [f for f in files if allowed_file(f)]
    return render_template('index.html', images=images)

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'files[]' not in request.files:
        flash('No file selected')
        return redirect(url_for('index'))
    
    files = request.files.getlist('files[]')
    uploaded = 0
    
    for file in files:
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            # Add timestamp to allow duplicate filenames
            name, ext = os.path.splitext(filename)
            import time
            timestamp = str(int(time.time() * 1000))
            filename = f"{name}_{timestamp}{ext}"
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            uploaded += 1
    
    flash(f'{uploaded} images uploaded successfully!')
    return redirect(url_for('index'))

@app.route('/detect_duplicates')
def detect_duplicates():
    files = os.listdir(app.config['UPLOAD_FOLDER'])
    images = [f for f in files if allowed_file(f)]
    
    if len(images) < 2:
        flash('Upload at least 2 images first!')
        return redirect(url_for('index'))
    
    # Extract face features from all images
    image_data = []
    for img in images:
        path = os.path.join(app.config['UPLOAD_FOLDER'], img)
        face_count, face_locations = detect_faces(path)
        face_hashes = extract_face_features(path)
        image_data.append({
            'name': img, 
            'faces': face_count,
            'face_hashes': face_hashes
        })
    
    # Find duplicates by comparing faces
    duplicates = []
    checked = set()
    
    for i in range(len(image_data)):
        if i in checked:
            continue
        
        # Skip images with no faces
        if not image_data[i]['face_hashes']:
            continue
        
        group = [image_data[i]]
        
        for j in range(i + 1, len(image_data)):
            if j in checked:
                continue
            
            # Skip images with no faces
            if not image_data[j]['face_hashes']:
                continue
            
            # Compare each face in image i with each face in image j
            is_duplicate = False
            for hash_i in image_data[i]['face_hashes']:
                for hash_j in image_data[j]['face_hashes']:
                    if compare_face_similarity(hash_i, hash_j, threshold=400):
                        is_duplicate = True
                        break
                if is_duplicate:
                    break
            
            if is_duplicate:
                group.append(image_data[j])
                checked.add(j)
        
        if len(group) > 1:
            duplicates.append(group)
            checked.add(i)
    
    total_images = len(images)
    total_faces = sum([img['faces'] for img in image_data])
    duplicate_count = len(duplicates)
    
    return render_template('index.html', 
                         images=images,
                         duplicates=duplicates,
                         total_images=total_images,
                         total_faces=total_faces,
                         duplicate_count=duplicate_count,
                         show_results=True)

@app.route('/clear')
def clear_all():
    files = os.listdir(app.config['UPLOAD_FOLDER'])
    for file in files:
        os.remove(os.path.join(app.config['UPLOAD_FOLDER'], file))
    flash('All images cleared!')
    return redirect(url_for('index'))

@app.route('/find_person', methods=['POST'])
def find_person():
    """Find a person from solo photo in group photos"""
    if 'solo_photo' not in request.files:
        flash('Please select a solo photo')
        return redirect(url_for('index'))
    
    solo_file = request.files['solo_photo']
    if not solo_file or not allowed_file(solo_file.filename):
        flash('Invalid solo photo')
        return redirect(url_for('index'))
    
    # Save solo photo temporarily
    import time
    timestamp = str(int(time.time() * 1000))
    solo_filename = f"solo_{timestamp}.jpg"
    solo_path = os.path.join(app.config['UPLOAD_FOLDER'], solo_filename)
    solo_file.save(solo_path)
    
    # Extract face from solo photo
    solo_face_hashes = extract_face_features(solo_path)
    
    if not solo_face_hashes:
        flash('No face detected in solo photo!')
        os.remove(solo_path)
        return redirect(url_for('index'))
    
    solo_face_hash = solo_face_hashes[0]  # Take first face
    
    # Get all other images
    files = os.listdir(app.config['UPLOAD_FOLDER'])
    images = [f for f in files if allowed_file(f) and f != solo_filename]
    
    matches = []
    
    for img in images:
        path = os.path.join(app.config['UPLOAD_FOLDER'], img)
        face_count, face_locations = detect_faces(path)
        
        if face_count == 0:
            continue
        
        # Extract face features
        face_hashes = extract_face_features(path)
        
        # Check if solo person is in this image
        matched_faces = []
        for idx, face_hash in enumerate(face_hashes):
            if compare_face_similarity(solo_face_hash, face_hash, threshold=400):
                if idx < len(face_locations):
                    matched_faces.append(face_locations[idx])
        
        if matched_faces:
            # Draw rectangles on matched faces
            highlighted_filename = f"highlighted_{img}"
            highlighted_path = os.path.join(app.config['UPLOAD_FOLDER'], highlighted_filename)
            
            img_cv = cv2.imread(path)
            for (x, y, w, h) in matched_faces:
                cv2.rectangle(img_cv, (x, y), (x+w, y+h), (0, 255, 0), 3)
                cv2.putText(img_cv, 'FOUND!', (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
            
            cv2.imwrite(highlighted_path, img_cv)
            
            matches.append({
                'original': img,
                'highlighted': highlighted_filename,
                'face_count': face_count,
                'matched_count': len(matched_faces)
            })
    
    # Clean up solo photo
    os.remove(solo_path)
    
    if not matches:
        flash('Person not found in any group photos!')
        return redirect(url_for('index'))
    
    return render_template('index.html', 
                         images=images,
                         matches=matches,
                         show_matches=True)

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

if __name__ == '__main__':
    app.run(debug=True, port=5000)