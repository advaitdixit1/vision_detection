FROM python:3.9-slim
WORKDIR /code

# Install your dependencies
COPY ./requirements.txt /code/requirements.txt

RUN pip install --no-cache-dir --upgrade pip
RUN pip install --no-cache-dir --upgrade -r /code/requirements.txt

# Copy all your project files into the cloud container
COPY . .

# HuggingFace requires servers to run on port 7860
CMD ["python", "app.py"]
