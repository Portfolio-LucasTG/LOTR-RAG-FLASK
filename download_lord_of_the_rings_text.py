import kagglehub
import os
os.environ["KAGGLEHUB_CACHE"] = "./datasets"
# Download latest version
path = kagglehub.dataset_download("ashishsinhaiitr/lord-of-the-rings-text")

print("Path to dataset files:", path)