# Face & Emotion Detection with MTCNN
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import StreamingHttpResponse
from userauth.utils import role_based_redirect
import cv2, os, cvzone, openpyxl, pytz, logging, uuid
import numpy as np
from .utils import get_filtered_attendance_queryset
from django.utils.timezone import now, localtime, now as django_now
from django.db.models import Count, Avg
from django.conf import settings
from django.template.loader import get_template
from io import BytesIO
from django.utils.dateparse import parse_date
from openpyxl.utils import get_column_letter
from xhtml2pdf import pisa
from django.http import HttpResponse
from scipy.spatial.distance import cosine
from django.http import JsonResponse
from base.models import Department
from userauth.models import CustomUser
from attendance.models import Attendance, FaceEmbedding, TemporaryFace
from datetime import datetime, timedelta, time
import time
from django.db.models import Q
from django.core.files.base import ContentFile
from django.utils import timezone
from insightface.app import FaceAnalysis

THRESHOLD = 0.5  # Adjust based on your experiments

logger = logging.getLogger(__name__)

def update_face_database(incremental=True):
    """
    Compute embeddings for new or updated users only.
    Saves to FaceEmbedding table.
    """
    logger.info("🔄 Updating face database...")

    app = FaceAnalysis(name='buffalo_s', providers=['CPUExecutionProvider'], allowed_modules=['detection', 'recognition'])
    app.prepare(ctx_id=0, det_size=(640, 640))

    members = CustomUser.objects.filter(Q(face_image__isnull=False) | Q(captured_image__isnull=False))
    face_db = {}

    for member in members:
        image_field = member.captured_image or member.face_image
        if not image_field:
            continue

        embedding_obj = getattr(member, "face_embedding", None)
        last_updated = embedding_obj.updated_at if embedding_obj else None
        photo_path = os.path.join(settings.MEDIA_ROOT, image_field.name)

        if not os.path.exists(photo_path):
            logger.warning(f"⚠️ Image not found for {member.email}")
            continue

        photo_mtime = datetime.fromtimestamp(os.path.getmtime(photo_path))
        needs_update = not embedding_obj or (photo_mtime > last_updated.replace(tzinfo=None) if last_updated else True)

        if incremental and not needs_update:
            face_db[str(member.id)] = {
                "id": member.id,
                "name": f"{member.first_name} {member.last_name}",
                "embedding": embedding_obj.embedding if embedding_obj else [],
            }
            continue

        image = cv2.imread(photo_path)
        if image is None:
            logger.warning(f"⚠️ Could not read image for {member.email}")
            continue

        faces = app.get(image)
        if not faces:
            logger.warning(f"⚠️ No face detected for {member.email}")
            continue

        embedding = faces[0].embedding.tolist()
        FaceEmbedding.objects.update_or_create(
            user=member,
            defaults={"embedding": embedding, "updated_at": timezone.now()},
        )

        face_db[str(member.id)] = {
            "id": member.id,
            "name": f"{member.first_name} {member.last_name}",
            "embedding": embedding,
        }

    logger.info(f"✅ Face database updated with {len(face_db)} embeddings.")
    return face_db

def recognize_face(face_embedding, database):
    """
    Compare the given face embedding with stored embeddings using cosine distance.
    Returns a tuple (name, distance, key) where key is the member's id (as string) if recognized.
    """
    best_match = None
    best_distance = float("inf")
    best_key = None
    
    for key, data in database.items():
        stored_embedding = np.array(data["embedding"])
        dist = cosine(face_embedding, stored_embedding)
        if dist < best_distance:
            best_distance = dist
            best_match = data["name"]
            best_key = key
    if best_distance < THRESHOLD:
        return best_match, best_distance, best_key
    else:
        return None, best_distance, None

def load_face_database():
    db = {}
    for item in FaceEmbedding.objects.select_related("user").all():
        member = item.user
        db[str(member.id)] = {
            "id": member.id,
            "name": f"{member.first_name} {member.last_name}",
            "gender": member.gender,
            "role": member.role,
            "department": member.department.name if member.department else "Congregation",
            "embedding": item.embedding,
        }
    return db

def find_similar_temp_face(new_embedding_bytes, threshold=0.35):
    """
    Check if an unrecognized face already exists in TemporaryFace.
    Prevents saving duplicates for the same unknown person.
    """
    new_embedding = np.frombuffer(new_embedding_bytes, dtype=np.float32)
    temp_faces = TemporaryFace.objects.filter(claimed=False)

    for temp_face in temp_faces:
        db_emb = np.frombuffer(temp_face.embedding, dtype=np.float32)
        distance = cosine(new_embedding, db_emb)
        if distance < threshold:
            return temp_face
    return None

def generate_frames():
    """
    Real-time camera stream that recognizes known faces and saves new unrecognized ones.
    """
    # Load known faces
    database = load_face_database() or update_face_database(incremental=False)

    # Initialize face detector/recognizer
    face_app = FaceAnalysis(
        name='buffalo_s',
        providers=['CPUExecutionProvider'],
        allowed_modules=['detection', 'recognition']
    )
    face_app.prepare(ctx_id=0, det_size=(640, 640))

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("❌ Cannot open webcam.")
        return

    lagos_tz = pytz.timezone("Africa/Lagos")
    last_refresh = time.time()

    def get_member_attr(key, attr, default="Unknown"):
        return database.get(str(key), {}).get(attr, default)

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("❌ Error: Cannot read frame.")
                break

            # Refresh known faces database every 10 minutes
            if time.time() - last_refresh > 600:
                print("♻️ Refreshing face database...")
                database = load_face_database()
                last_refresh = time.time()

            faces = face_app.get(frame)
            now_local = django_now().astimezone(lagos_tz)
            today = now_local.date()

            for face in faces:
                bbox = face.bbox.astype(int)
                x1, y1, x2, y2 = bbox
                width, height = x2 - x1, y2 - y1

                embedding = face.embedding
                rec_name, distance, rec_key = recognize_face(embedding, database)

                # ------------------ Recognized Faces ------------------
                if rec_key:
                    record, created = Attendance.objects.get_or_create(
                        member_id=rec_key,
                        date=today,
                        defaults={'face_detections': 0}
                    )
                    record.face_detections += 1
                    record.save()

                    rect_color = (0, 255, 0)  # green for recognized
                    label = f"{rec_name} ({distance:.2f})"
                    det_count = record.face_detections

                # ------------------ Unrecognized Faces ------------------
                else:
                    embedding_bytes = embedding.tobytes()
                    existing_temp = find_similar_temp_face(embedding_bytes)

                    if existing_temp:
                        # Update existing unrecognized record
                        existing_temp.detection_count += 1
                        existing_temp.last_seen = django_now()
                        existing_temp.save()
                        label = f"Unrecognized #{str(existing_temp.id)[:8]}"
                    else:
                        # Save a new temporary unrecognized face
                        roi_img = frame[y1:y2, x1:x2]
                        if roi_img.size > 0:
                            ret_roi, buffer_roi = cv2.imencode('.jpg', roi_img)
                            if ret_roi:
                                roi_bytes = buffer_roi.tobytes()
                                file_name = f"tempface_{uuid.uuid4()}.jpg"
                                roi_file = ContentFile(roi_bytes, name=file_name)

                                TemporaryFace.objects.create(
                                    face_image=roi_file,
                                    embedding=embedding_bytes
                                )
                                label = "New Unrecognized Face"
                        else:
                            label = "Unrecognized (No ROI)"
                    rect_color = (255, 215, 0)  # gold for unrecognized
                    det_count = "N/A"

                # ------------------ Draw UI ------------------
                cvzone.cornerRect(frame, (x1, y1, width, height), rt=0, colorC=rect_color)
                cv2.putText(frame, label, (x1, y1 - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, rect_color, 1)
                cv2.putText(frame, f"Detections: {det_count}", (x1, y2 + 20),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, rect_color, 1)

            # Encode frame for HTTP streaming
            ret_encode, buffer = cv2.imencode('.jpg', frame)
            if not ret_encode:
                continue

            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

    finally:
        cap.release()

def video_feed(request):
    return StreamingHttpResponse(generate_frames(), content_type="multipart/x-mixed-replace; boundary=frame")

@login_required
def take_attendance(request):
    if request.user.role not in ['ushering_head_admin','super_admin']:
        messages.warning(request, f"You are not allowed to take attendance as a {request.user.role}")
        return role_based_redirect(request.user)
    else:
        today = now().date()  # Get today's date
        query = Attendance.objects.select_related("member").filter(date=today).order_by("-date", "-time")

        # Handle filtering by date range with millisecond precision
        start_date = request.GET.get("start_date")
        end_date = request.GET.get("end_date")

        if start_date and end_date:
            try:
                # Convert string to datetime with milliseconds
                start_dt = datetime.datetime.strptime(start_date, "%Y-%m-%dT%H:%M:%S.%fZ")
                end_dt = datetime.datetime.strptime(end_date, "%Y-%m-%dT%H:%M:%S.%fZ")

                # Extract date and time separately
                start_date = start_dt.date()
                start_time = start_dt.time()
                end_date = end_dt.date()
                end_time = end_dt.time()

                # Filter using separate date and time fields
                query = query.filter(
                    date__range=(start_date, end_date),
                    time__range=(start_time, end_time)
                )
            except ValueError:
                pass  # Ignore invalid date formats

        # Handle sorting options
        sort_by = request.GET.get("sort_by")
        if sort_by == "recent":
            query = query.order_by("-date", "-time")
        elif sort_by == "oldest":
            query = query.order_by("date", "time")

        context = {"attendance_records": query, "today": today}
    return render(request, "attendance/take-attendance.html", context)

@login_required
def attendance_admin(request):
    if request.user.role not in ['super_admin', 'parish_pastor']:
        messages.warning(request, "Access denied.")
        return role_based_redirect(request.user)

    member_roles = ['member']
    records = Attendance.objects.filter(role__in=member_roles)

    # ---- Filters ----
    date_type = request.GET.get('date_type')
    filter_date = request.GET.get('filter_date')
    emotion = request.GET.get('emotion')
    department = request.GET.get('department')

    # 1. Filter by date_type and filter_date
    if filter_date:
        selected_date = parse_date(filter_date)
        if selected_date and date_type:
            if date_type == "daily":
                records = records.filter(date=selected_date)
            elif date_type == "weekly":
                start_of_week = selected_date - timedelta(days=selected_date.weekday())
                end_of_week = start_of_week + timedelta(days=6)
                records = records.filter(date__range=(start_of_week, end_of_week))
            elif date_type == "monthly":
                records = records.filter(date__year=selected_date.year, date__month=selected_date.month)
            elif date_type == "quarterly":
                month = selected_date.month
                quarter = ((month - 1) // 3) + 1
                start_month = (quarter - 1) * 3 + 1
                end_month = start_month + 2
                records = records.filter(
                    date__year=selected_date.year,
                    date__month__gte=start_month,
                    date__month__lte=end_month
                )

    # 2. Filter by emotion
    if emotion:
        records = records.filter(recognized_emotion=emotion)

    # 3. Filter by department
    if department:
        records = records.filter(department__name=department)

    # ---- Additional Data ----
    departments = Department.objects.all().order_by('name')
    all_members = CustomUser.objects.filter(role__in=member_roles)
    present_member_ids = records.values_list('member_id', flat=True).distinct()
    absent_members = all_members.exclude(id__in=present_member_ids)

    emotions = ["happy", "sad", "angry", "neutral", "surprised", "disgusted", "fearful"]

    # ---- Late Calculation ----
    expected_time = time(7, 0, 0)
    late_attendance = []
    for record in records:
        late_minutes = None
        if record.time and record.time > expected_time:
            actual_time = datetime.combine(datetime.today(), record.time)
            expected_datetime = datetime.combine(datetime.today(), expected_time)
            late_minutes = int((actual_time - expected_datetime).total_seconds() // 60)
        late_attendance.append({'record': record, 'late_minutes': late_minutes})

    late_attendance_count = len([a for a in late_attendance if a['late_minutes'] is not None])

    return render(request, 'attendance/attendance-admin.html', {
        'attendance_data': late_attendance,
        'departments': departments,
        'absent_members': absent_members,
        'records': records,
        'late_attendance_count': late_attendance_count,
        'emotions': emotions,
    })

@login_required
def attendance_member(request):
    if request.user.role not in ['ushering_head_admin', 'super_admin', 'parish_pastor']:
        messages.warning(request, "Access denied.")
        return role_based_redirect(request.user)

    member_roles = ['member']
    records = Attendance.objects.filter(role__in=member_roles)

    # ---- Filters ----
    date_type = request.GET.get('date_type')
    filter_date = request.GET.get('filter_date')
    emotion = request.GET.get('emotion')
    department = request.GET.get('department')

    # 1. Filter by date_type and filter_date
    if filter_date:
        selected_date = parse_date(filter_date)
        if selected_date and date_type:
            if date_type == "daily":
                records = records.filter(date=selected_date)
            elif date_type == "weekly":
                start_of_week = selected_date - timedelta(days=selected_date.weekday())
                end_of_week = start_of_week + timedelta(days=6)
                records = records.filter(date__range=(start_of_week, end_of_week))
            elif date_type == "monthly":
                records = records.filter(date__year=selected_date.year, date__month=selected_date.month)
            elif date_type == "quarterly":
                month = selected_date.month
                quarter = ((month - 1) // 3) + 1
                start_month = (quarter - 1) * 3 + 1
                end_month = start_month + 2
                records = records.filter(
                    date__year=selected_date.year,
                    date__month__gte=start_month,
                    date__month__lte=end_month
                )

    # 2. Filter by emotion
    if emotion:
        records = records.filter(recognized_emotion=emotion)

    # 3. Filter by department
    if department:
        records = records.filter(department__name=department)

    # ---- Additional Data ----
    departments = Department.objects.all().order_by('name')
    all_members = CustomUser.objects.filter(role__in=member_roles)
    present_member_ids = records.values_list('member_id', flat=True).distinct()
    absent_members = all_members.exclude(id__in=present_member_ids)

    emotions = ["happy", "sad", "angry", "neutral", "surprised", "disgusted", "fearful"]

    # ---- Late Calculation ----
    expected_time = time(7, 0, 0)
    late_attendance = []
    for record in records:
        late_minutes = None
        if record.time and record.time > expected_time:
            actual_time = datetime.combine(datetime.today(), record.time)
            expected_datetime = datetime.combine(datetime.today(), expected_time)
            late_minutes = int((actual_time - expected_datetime).total_seconds() // 60)
        late_attendance.append({'record': record, 'late_minutes': late_minutes})

    late_attendance_count = len([a for a in late_attendance if a['late_minutes'] is not None])

    return render(request, 'attendance/attendance-member.html', {
        'attendance_data': late_attendance,
        'departments': departments,
        'absent_members': absent_members,
        'records': records,
        'late_attendance_count': late_attendance_count,
        'emotions': emotions,
    })

@login_required
def attendance_table(request):
    role_choices = [
        ("super_admin", "Super admin"),
        ("parish_pastor", "Parish Pastor"),
        ("ushering_head_admin", "Ushering Head admin"),
        ("department_head", "Department head"),
        ("usher_admin", "Usher admin"),
        ("member", "Member"),
    ]
    
    if request.user.role not in ['ushering_head_admin', 'super_admin', 'parish_pastor']:
        messages.warning(request, f"You are not allowed to view member attendance as a {request.user.role}")
        return role_based_redirect(request.user)

    today = now().date()
    this_week_start = today - timedelta(days=today.weekday())
    last_week_start = this_week_start - timedelta(days=7)
    last_week_end = this_week_start - timedelta(days=1)
    this_month_start = today.replace(day=1)
    last_month_end = this_month_start - timedelta(days=1)
    last_month_start = last_month_end.replace(day=1)

    # Attendance Today
    attendance_today_count = Attendance.objects.filter(date=today).count()

    # This week vs last week growth
    this_week_count = Attendance.objects.filter(date__range=(this_week_start, today)).count()
    last_week_count = Attendance.objects.filter(date__range=(last_week_start, last_week_end)).count()
    weekly_growth = 0
    if last_week_count > 0:
        weekly_growth = round(((this_week_count - last_week_count) / last_week_count) * 100)

    # This month vs last month growth
    this_month_count = Attendance.objects.filter(date__gte=this_month_start).count()
    last_month_count = Attendance.objects.filter(date__range=(last_month_start, last_month_end)).count()
    monthly_growth = 0
    if last_month_count > 0:
        monthly_growth = round(((this_month_count - last_month_count) / last_month_count) * 100)

    # Unique members this month
    unique_members_month = Attendance.objects.filter(date__gte=this_month_start).values('member_id').distinct().count()

    # Most common emotion today
    emotion_today = (
        Attendance.objects.filter(date=today)
        .values('recognized_emotion')
        .annotate(count=Count('recognized_emotion'))
        .order_by('-count')
        .first()
    )
    top_emotion = emotion_today['recognized_emotion'].capitalize() if emotion_today else 'N/A'
    
    # Weekly average emotion logic
    this_week_start = today - timedelta(days=today.weekday())
    weekly_emotion_data = (
        Attendance.objects.filter(date__gte=this_week_start)
        .values('recognized_emotion')
        .annotate(count=Count('recognized_emotion'))
        .order_by('-count')
        .first()
    )

    average_weekly_emotion = weekly_emotion_data['recognized_emotion'].capitalize() if weekly_emotion_data else 'N/A'

    # Recognition accuracy
    all_confidences = Attendance.objects.filter(date=today).aggregate(avg=Avg('distance'))
    recognition_accuracy = round(all_confidences['avg']) if all_confidences['avg'] else 0

    # New vs returning attendees
    today_attendance_ids = Attendance.objects.filter(date=today).values_list('member_id', flat=True)
    #new_attendees = CustomUser.objects.filter(id__in=today_attendance_ids, created_at__date=today).count()
    #returning_attendees = Attendance.objects.filter(date=today).count() - new_attendees
    
    attendance_today = Attendance.objects.filter(date=today)
    
    # Current time and date
    current_time = localtime().strftime('%I:%M %p')  # e.g., '03:45 PM'
    current_date = localtime().strftime('%A, %B %d, %Y')  # e.g., 'Thursday, May 09, 2025'

     # First arrival of the day
    earliest_attendance = attendance_today.order_by('time').first()
    earliest_arrival = earliest_attendance.time.strftime('%I:%M %p') if earliest_attendance else 'N/A'

    # Average arrival time workaround for SQLite
    total_seconds = 0
    count = 0
    for att in attendance_today:
        # Convert time object to seconds since midnight
        total_seconds += att.time.hour * 3600 + att.time.minute * 60 + att.time.second
        count += 1

    if count > 0:
        avg_seconds = total_seconds // count
        avg_time = (datetime.min + timedelta(seconds=avg_seconds)).time()
        average_arrival_time = avg_time.strftime('%I:%M %p')
    else:
        average_arrival_time = 'N/A'
        
    attendances = get_filtered_attendance_queryset(request)
    selected_date = request.GET.get('date')

    context = {
        'roles': role_choices,
        'attendances': attendances,
        'selected_date': selected_date,
        'attendance_today': attendance_today_count,
        'weekly_growth': weekly_growth,
        'monthly_growth': monthly_growth,
        'unique_members_month': unique_members_month,
        'top_emotion': top_emotion,
        'average_weekly_emotion': average_weekly_emotion,
        'recognition_accuracy': recognition_accuracy,
        #'returning_attendees': returning_attendees,
        #'new_attendees': new_attendees,
        'current_time': current_time,
        'current_date': current_date,
        'earliest_arrival': earliest_arrival,
        'average_arrival_time': average_arrival_time,
    }

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return render(request, 'attendance/partials/attendance-table-content.html', context)

    return render(request, 'attendance/attendance-table.html', context)

@login_required
def attendance_report(requests):
    if requests.user.role not in ['ushering_head_admin', 'super_admin', 'parish_admin']:
        messages.warning(requests, f"You are not allowed to view attendance report as a {requests.user.role}")
        return role_based_redirect(requests.user)
    return render(requests, 'attendance/attendance-report.html')

@login_required
def attendance_chart(request):
    if request.user.role not in ['ushering_head_admin', 'super_admin', 'usher_admin']:
        messages.warning(request, f"You are not allowed to take attendance as a {request.user.role}")
        return role_based_redirect(request.user)
    
    return render(request, 'attendance/attendance-chart.html')

def attendance_metrics_data(request):
    metric = request.GET.get('metric')
    sub_metric = request.GET.get('subMetric')
    date_type = request.GET.get('dateType')
    date_value = request.GET.get('filterDate')

    data = {}
    queryset = Attendance.objects.all()

    # Apply date filtering logic
    if date_type == 'daily' and date_value:
        queryset = queryset.filter(date=date_value)
    elif date_type == 'weekly' and date_value:
        year, week = date_value.split("-W")
        queryset = queryset.filter(date__week=week, date__year=year)
    elif date_type == 'monthly' and date_value:
        year, month = date_value.split("-")
        queryset = queryset.filter(date__year=year, date__month=month)
    elif date_type == 'quarterly' and date_value:
        month_range = {
            "Q1": (1, 3),
            "Q2": (4, 6),
            "Q3": (7, 9),
            "Q4": (10, 12),
        }.get(date_value)
        if month_range:
            queryset = queryset.filter(date__month__gte=month_range[0], date__month__lte=month_range[1])

    # Handle metrics
    if metric == "gender":
        if sub_metric == "monthly_gender":
            data = queryset.values("gender", "date__month").annotate(total=Count("id"))
        else:
            data = queryset.values("gender").annotate(total=Count("id"))

    elif metric == "weekday":
        data = queryset.extra(select={'weekday': 'EXTRACT(DOW FROM date)'}).values("weekday").annotate(total=Count("id"))

    elif metric == "emotion":
        data = queryset.values("recognized_emotion").annotate(total=Count("id"))

    elif metric == "time":
        data = queryset.values("time").annotate(total=Count("id"))

    elif metric == "monthly":
        data = queryset.values("date__month").annotate(total=Count("id"))

    elif metric == "age":
        data = queryset.select_related("member").values("member__age").annotate(total=Count("id"))

    elif metric == "role":
        data = queryset.values("role").annotate(total=Count("id"))

    return JsonResponse(list(data), safe=False)

def export_attendance_pdf(request):
    attendances = get_filtered_attendance_queryset(request)
    selected_date = request.GET.get('date')

    # Build absolute face_roi paths for each attendance record
    for attendance in attendances:
        if attendance.face_roi:
            attendance.absolute_face_roi_path = os.path.join(settings.MEDIA_ROOT, attendance.face_roi.name)
        else:
            attendance.absolute_face_roi_path = None

    template = get_template('attendance/exports/attendance-pdf.html')
    html = template.render({
        'attendances': attendances,
        'selected_date': selected_date,
    })

    result = BytesIO()
    pdf = pisa.pisaDocument(BytesIO(html.encode("UTF-8")), dest=result)

    filename = f"Attendance for {parse_date(selected_date).strftime('%d-%m-%Y')}" if selected_date else "All Face Recognition Attendance Record"

    if not pdf.err:
        response = HttpResponse(result.getvalue(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}.pdf"'
        return response
    else:
        return HttpResponse("Error generating PDF", status=500)

def export_attendance_excel(request):
    attendances = get_filtered_attendance_queryset(request)
    selected_date = request.GET.get('date')

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Attendance Records"

    headers = ['Date', 'Time', 'Full Name', 'Gender', 'Emotion', 'Role']
    for col_num, header in enumerate(headers, 1):
        ws[f'{get_column_letter(col_num)}1'] = header

    for row_num, attendance in enumerate(attendances, 2):
        ws[f'A{row_num}'] = attendance.date.strftime('%Y-%m-%d')
        ws[f'B{row_num}'] = attendance.time.strftime('%H:%M:%S')
        ws[f'C{row_num}'] = attendance.member.first_name+' '+attendance.member.last_name
        ws[f'D{row_num}'] = attendance.gender
        ws[f'E{row_num}'] = attendance.recognized_emotion
        ws[f'F{row_num}'] = attendance.role

    filename = f"Attendance for {parse_date(selected_date).strftime('%d-%m-%Y')}" if selected_date else "All Face Recognition Attendance Record"

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="{filename}.xlsx"'
    wb.save(response)
    return response