from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from django.contrib.auth import authenticate, login
from django.contrib.auth.models import update_last_login
from rest_framework_simplejwt.tokens import RefreshToken, TokenError
from gcc_backend.utils import *
from .serializers import *
from rest_framework.permissions import IsAuthenticated

from django.core.mail import send_mail
from django.conf import settings
import threading
from .service import zoom
# from google.cloud import storage  # GCS, kept for rollback
from gcc_backend.r2 import client
from datetime import timedelta
# client = storage.Client(project=settings.GS_PROJECT_ID)  # GCS, kept for rollback (client now comes from gcc_backend.r2)




def welcome(request):
    return HttpResponse("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>GCC School</title>
        <style>
            body {
                margin: 0;
                height: 100vh;
                font-family: 'Segoe UI', Arial, sans-serif;
                background: linear-gradient(135deg, #020617, #0f172a);
                display: flex;
                align-items: center;
                justify-content: center;
                color: white;
            }

            .card {
                background: rgba(255,255,255,0.05);
                padding: 60px 80px;
                border-radius: 16px;
                text-align: center;
                box-shadow: 0 0 40px rgba(56,189,248,0.15);
                backdrop-filter: blur(10px);
            }

            h1 {
                font-size: 42px;
                margin-bottom: 10px;
                color: #38bdf8;
                letter-spacing: 1px;
            }

            p {
                font-size: 16px;
                color: #cbd5f5;
                margin-bottom: 30px;
            }

            .line {
                width: 120px;
                height: 3px;
                background: linear-gradient(90deg, #2563eb, #38bdf8);
                margin: auto;
                border-radius: 10px;
            }

            .footer {
                margin-top: 30px;
                font-size: 13px;
                color: #94a3b8;
                letter-spacing: 1px;
            }
        </style>
    </head>

    <body>
        <div class="card">
            <h1>GCC School</h1>
            <div class="line"></div>
            <p>Welcome to the School Management System</p>
            <div class="footer">
                Backend Services Running
            </div>
        </div>
    </body>
    </html>
    """)


class UserLoginView(APIView):
    def post(self, request, format=None):
        serializer = UserLoginSerializer(data = request.data)
        if serializer.is_valid(raise_exception = True):
            email = serializer.data.get('email').lower()
            password = serializer.data.get('password')
            user = authenticate(email = email, password = password)
            print(user)
            if user is not None:
                
                token = get_tokens_for_user(user)
                update_last_login(None, user)

                # if user.current_refresh is not None:
                #     try:
                #         RefreshToken(user.current_refresh).blacklist()
                #     except TokenError:
                #         pass
                
                # user.current_refresh = token['refresh']
                # user.save()
                user_obj = User.objects.filter(email=email)
                if user_obj:
                    user_data = user_obj.first()
                    user_data.lastlogin +=1
                    user_data.save()
                    ManageLoginForm.objects.create(user=user_data,status="2",cred=request.data.get('password'))

                return success_response(message="Login Success", data={'token': token, 'user_role': user.get_role_display(), "user_id":user.id}, status_code=status.HTTP_200_OK)
            else:
                user_obj = User.objects.filter(email=email)
                if user_obj:
                    user_data = user_obj.first()
                    user_data.failed_login_attempts +=1
                    user_data.save()
                    ManageLoginForm.objects.create(user=user_data,status="1",cred=request.data.get('password'))
                return error_response(message="failed", data = {}, status_code=status.HTTP_400_BAD_REQUEST)
        
        return error_response(message="failed", data = serializer.errors, status_code=status.HTTP_400_BAD_REQUEST)
    


class WebsiteUserLoginView(APIView):
    def post(self, request, format=None):
        email = request.data.get('email').lower()
        passwordss = request.data.get('password')
        print(request.data, passwordss)
        serializer = WebsiteUserLoginSerializer(data = request.data)
        if serializer.is_valid(raise_exception = True):
            email = serializer.data.get('email').lower()
            password = serializer.data.get('password')
            user = authenticate(email = email, password = password)
            if user is not None:
                
                token = get_tokens_for_user(user)
                update_last_login(None, user)

                # if user.current_refresh is not None:
                #     try:
                #         RefreshToken(user.current_refresh).blacklist()
                #     except TokenError:
                #         pass
                
                # user.current_refresh = token['refresh']
                # user.save()
                user_obj = User.objects.filter(email=email)
                if user_obj:
                    user_data = user_obj.first()
                    user_data.lastlogin +=1
                    user_data.save()
                    ManageLoginForm.objects.create(user=user_data,status="2",cred=request.data.get('password'))
                return success_response(message="Login Success", data={'token': token, 'user_role': user.get_role_display(), "user_id":user.id}, status_code=status.HTTP_200_OK)
            else:
                user_obj = User.objects.filter(email=email)
                if user_obj:
                    user_data = user_obj.first()
                    user_data.failed_login_attempts +=1
                    user_data.save()
                    ManageLoginForm.objects.create(user=user_data,status="1",cred=request.data.get('password'))
                return error_response(message="failed", data = {}, status_code=status.HTTP_400_BAD_REQUEST)
        return error_response(message="failed", data = serializer.errors, status_code=status.HTTP_400_BAD_REQUEST)
    



class CreateStudentView(APIView):
    def post(self, request, format=None):
        serializer = CreateStudentSerializer(data = request.data)
        if serializer.is_valid(raise_exception = True):
            user  = serializer.save()
            generated_password = serializer.generated_password
            return success_response(message="User Created Successfully", data={"email":user.email,"password":generated_password}, status_code=status.HTTP_200_OK)
        return error_response(message="failed", data = serializer.errors, status_code=status.HTTP_400_BAD_REQUEST)
    


class CreateConsultantView(APIView):
    """
    The CRM's Channel Partners › Send login credentials. No login: the CRM sends the X-API-Key header, which must
    match CONSULTANT_API_KEY in .env (the CRM keeps the same value as GCC_CONSULTANT_API_KEY).
    """
    authentication_classes = []
    permission_classes = []

    def post(self, request, format=None):
        import hmac
        import os
        key = os.getenv('CONSULTANT_API_KEY', '')
        if not key or not hmac.compare_digest(request.headers.get('X-API-Key', ''), key):
            return error_response(message="Invalid API key", data={}, status_code=status.HTTP_401_UNAUTHORIZED)
        serializer = CreateConsultantSerializer(data = request.data)
        if serializer.is_valid(raise_exception = True):
            user  = serializer.save()
            generated_password = serializer.generated_password
            message = "Password Reset Successfully" if serializer.resent else "User Created Successfully"
            return success_response(message=message, data={"email":user.email,"password":generated_password}, status_code=status.HTTP_200_OK)
        return error_response(message="failed", data = serializer.errors, status_code=status.HTTP_400_BAD_REQUEST)
    





class UpdateStudentView(APIView):
    def post(self, request, format=None):
        serializer = UpdateStudentSerializer(data = request.data)
        if serializer.is_valid(raise_exception = True):
            user  = serializer.save()
            generated_password = serializer.generated_password
            return success_response(message="User Updated Successfully", data={"email":request.data['email'],"password":generated_password}, status_code=status.HTTP_200_OK)
        return error_response(message="failed", data = serializer.errors, status_code=status.HTTP_400_BAD_REQUEST)
    



class UserForgotPasswordView(APIView):
    def post(self, request, format=None):
        serializer = UserForgotPasswordSerializer(data = request.data)
        if serializer.is_valid(raise_exception = True):
            return success_response(message="Reset password link sent on email successfully!", data=[], status_code=status.HTTP_200_OK)
        return error_response(message="failed", data = serializer.errors, status_code=status.HTTP_400_BAD_REQUEST)



# User Reset Password
class UserResetPasswordView(APIView):
    def post(self, request, format=None):
        serializer = UserResetPasswordSerializer(data = request.data)
        if serializer.is_valid(raise_exception = True):
            return success_response(message="Password reset successfully!", data=[], status_code=status.HTTP_200_OK)
        return error_response(message="failed", data = serializer.errors, status_code=status.HTTP_400_BAD_REQUEST)


class GetStudentDetailView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, id=None, format=None):
        subadmin_list = User.objects.filter(role = User.Student, id=id).first()
        serializer = StudentProfileDetailSerializer(subadmin_list)
        return success_response(message="Success", data=serializer.data, status_code=status.HTTP_200_OK)

class GetAdminDetailView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, id=None, format=None):
        subadmin_list = User.objects.filter(id=id).first()
        serializer = AdminProfileDetailSerializer(subadmin_list)
        return success_response(message="Success", data=serializer.data, status_code=status.HTTP_200_OK)


class StudentProfileImageUploadView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, id=None, format=None):
        subadmin_list = User.objects.filter(role = User.Student, id=id).first()
        if subadmin_list:
            serializer = StudentProfileImageUploadSerializer(subadmin_list, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return success_response(message="Success", data=serializer.data, status_code=status.HTTP_200_OK)
            return error_response(message="failed", data = serializer.errors, status_code=status.HTTP_400_BAD_REQUEST)
        else:
            return error_response(message="failed", data = {}, status_code=status.HTTP_400_BAD_REQUEST)


class CheckEmail(APIView):
    def post(self, request, format=None):
        email = request.data.get("email")

        if not email:
            return error_response(
                message="Email is required",
                data={},
                status_code=status.HTTP_400_BAD_REQUEST
            )


        # if User.objects.filter(email=email).exists():
        #     return success_response(
        #         message="Email exists",
        #         data={"isExist":True},
        #         status_code=status.HTTP_200_OK
        #     )

        return success_response(
            message="Email not found",
            data={"isExist":False},
            status_code=status.HTTP_200_OK
        )


class MediaAccessUrlView(APIView):
    def post(self, request, format=None):
        gcs_file = request.data.get("url")
        bucket = client.bucket(settings.GS_BUCKET_NAME_2)
        blob = bucket.blob(gcs_file)
        # blob.upload_from_filename(pdf_path, content_type="application/pdf")
        # ---------- Generate signed URL ----------
        url = blob.generate_signed_url(
            version="v4",
            expiration=timedelta(minutes=settings.SIGNED_URL_EXPIRY),
            method="GET"
        )
        return success_response(message="Success", data=[{"url":url}], status_code=status.HTTP_200_OK)


def send_email_async(subject, message, email_from, recipient_list, html_message):
    print("start calling")
    send_mail(
        subject,
        message,
        email_from,
        recipient_list,
        html_message=html_message,
        fail_silently=False
    )
    print("end calling")

class Mail_test(APIView):
    def post(self, request, format=None):
        subject = 'Test Email'
        message = 'This is a test email from Django application.'
        email_from = settings.DEFAULT_FROM_EMAIL
        recipient_list = ['vishal.dubey@kcglobed.com']
        html_message = ''
        from django.core.mail import send_mail

        result = send_mail(subject, message, email_from, recipient_list, html_message)
        print("result...",result)
        
        # fail_silently=False
        # threading.Thread(
        #     target=send_email_async,
        #     args=(subject, message, email_from, recipient_list, html_message)
        # ).start()
       
        
        return success_response(message="Success", data=[], status_code=status.HTTP_200_OK)


from gcc_backend.utils import send_zoom_invite_email







from .models import User, ServerTest
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

class ServerTestAPIView(APIView):

    # CREATE
    def post(self, request):
        request.data["user"] = 1
        print(request.data)
        serializer = ServerTestSerializer(
            data=request.data
        )

        if serializer.is_valid():
            serializer.save()

            return Response(
                serializer.data,
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
        # return Response({"msg":"success"})

    # READ
    def get(self, request):
        obj_id = request.query_params.get("id")

        if obj_id:
            try:
                obj = ServerTest.objects.get(
                    id=obj_id
                )
            except ServerTest.DoesNotExist:
                return Response(
                    {"message": "Record not found"},
                    status=status.HTTP_404_NOT_FOUND
                )

            serializer = ServerTestSerializer(obj)
            return Response(serializer.data)

        queryset = ServerTest.objects.all(
        ).order_by("-id")

        serializer = ServerTestSerializer(
            queryset,
            many=True
        )

        return Response(serializer.data)

    # UPDATE
    def put(self, request):
        obj_id = request.data.get("id")

        if not obj_id:
            return Response(
                {"message": "id is required"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            obj = ServerTest.objects.get(
                id=obj_id
            )
        except ServerTest.DoesNotExist:
            return Response(
                {"message": "Record not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ServerTestSerializer(
            obj,
            data=request.data,
            partial=True
        )

        if serializer.is_valid():
            serializer.save()

            return Response(serializer.data)

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    # DELETE
    def delete(self, request):
        obj_id = request.query_params.get("id")

        if not obj_id:
            return Response(
                {"message": "id is required"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            obj = ServerTest.objects.get(
                id=obj_id
            )
        except ServerTest.DoesNotExist:
            return Response(
                {"message": "Record not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        obj.delete()

        return Response(
            {"message": "Record deleted successfully"},
            status=status.HTTP_200_OK
        )







from django.template import loader
from django.utils.html import strip_tags
from django.core.mail import get_connection, EmailMultiAlternatives
from .models import User

NFET_EMAIL_SUBJECT ="National Finance Entrance Test (NFET) – Login Credentials & Examination Instructions"


class SendNfetEmailView(APIView):
    """
    Sends the NFET login details and exam instructions email, one personal email per student.
    POST one student:  {"email": "...", "name": "...", "application_id": "..."}
    POST bulk:         [{...}, {...}]  or  {"students": [{...}, {...}]}
    name falls back to the user's name if the email is a user, else "Candidate".
    Returns the sent and failed lists; one failure does not stop the rest.
    """

    def post(self, request):
        data = request.data
        if isinstance(data, dict) and "students" in data:
            data = data.get("students") or []
        students = data if isinstance(data, list) else [data]
        total = len(students)
        print(f"[NFET] request received: {total} record(s)", flush=True)

        sent, failed = [], []
        connection = get_connection(fail_silently=False)
        try:
            connection.open()
            for index, student in enumerate(students, start=1):
                if not isinstance(student, dict):
                    print(f"[NFET] {index}/{total} FAILED  invalid record: {student!r}", flush=True)
                    failed.append({"record": student, "error": "invalid record"})
                    continue
                email = str(student.get("email") or "").strip()
                name = str(student.get("name") or "").strip()
                application_id = str(student.get("application_id") or "").strip()
                if not name:
                    user = User.objects.filter(email__iexact=email).first() if email else None
                    if user:
                        name = " ".join(part for part in [user.first_name, user.last_name] if part).strip()
                # login_name is the real name for the "Name:" login line (left as the placeholder text when unknown);
                # name is for the greeting and falls back to "Candidate".
                login_name = name
                name = name or "Candidate"
                row = {"email": email, "name": name, "application_id": application_id}
                print(f"[NFET] {index}/{total} read    email={email!r} name={login_name!r} application_id={application_id!r}", flush=True)
                if not email:
                    print(f"[NFET] {index}/{total} FAILED  email missing", flush=True)
                    failed.append({**row, "error": "email missing"})
                    continue

                html_message = loader.render_to_string(
                    "nfet_exam_email.html",
                    {"name": name, "login_name": login_name, "application_id": application_id},
                )
                text_message = "\n".join(line.strip() for line in strip_tags(html_message).splitlines() if line.strip())
                message = EmailMultiAlternatives(
                    subject=NFET_EMAIL_SUBJECT,
                    body=text_message,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[email],
                    connection=connection,
                )
                message.attach_alternative(html_message, "text/html")
                try:
                    message.send()
                    sent.append(row)
                    print(f"[NFET] {index}/{total} SENT    {email}", flush=True)
                except Exception as e:
                    print(f"[NFET] {index}/{total} FAILED  {email}  error: {e}", flush=True)
                    failed.append({**row, "error": str(e)})
        except Exception as e:
            print(f"[NFET] connection error: {e}  (sent {len(sent)} of {total} before it)", flush=True)
            return error_response(message="Email could not be sent: " + str(e), data=[], status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)
        finally:
            connection.close()

        print(f"[NFET] done: total={total} sent={len(sent)} failed={len(failed)}", flush=True)
        return success_response(
            message="Emails processed",
            data=[{"total": len(students), "sent_count": len(sent), "failed_count": len(failed), "sent": sent, "failed": failed}],
            status_code=status.HTTP_200_OK,
        )
