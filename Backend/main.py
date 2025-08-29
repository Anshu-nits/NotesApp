from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, timedelta
from passlib.context import CryptContext
from jose import JWTError, jwt
from bson import ObjectId
import os
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="Notes API", version="1.0.0")

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
MONGODB_URL = os.getenv("MONGODB_URL", "mongodb_url")
SECRET_KEY = os.getenv("SECRET_KEY", "secret_key")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# MongoDB connection
client = AsyncIOMotorClient(MONGODB_URL)
database = client.notes_app

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()

# Pydantic Models
class PyObjectId(ObjectId):
    @classmethod
    def __get_validators__(cls):
        yield cls.validate

    @classmethod
    def validate(cls, v):
        if not ObjectId.is_valid(v):
            raise ValueError("Invalid objectid")
        return ObjectId(v)

    @classmethod
    def __modify_schema__(cls, field_schema):
        field_schema.update(type="string")

class User(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    email: str
    full_name: str
    password_hash: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        allow_population_by_field_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}

class UserCreate(BaseModel):
    email: str
    password: str
    full_name: str

class UserLogin(BaseModel):
    email: str
    password: str

class Note(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: PyObjectId
    title: str
    content: Optional[str] = ""
    tags: List[str] = []
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        allow_population_by_field_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}

class NoteCreate(BaseModel):
    title: str
    content: Optional[str] = ""
    tags: List[str] = []

class NoteUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    tags: Optional[List[str]] = None

class Token(BaseModel):
    access_token: str
    token_type: str
    user: dict

# Helper functions
def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        token = credentials.credentials
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = await database.users.find_one({"_id": ObjectId(user_id)})
    if user is None:
        raise credentials_exception
    return user

# Auth Routes
@app.post("/auth/register", response_model=Token)
async def register(user: UserCreate):
    # Check if user exists
    existing_user = await database.users.find_one({"email": user.email})
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Create user
    hashed_password = get_password_hash(user.password)
    new_user = {
        "email": user.email,
        "full_name": user.full_name,
        "password_hash": hashed_password,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow()
    }
    
    result = await database.users.insert_one(new_user)
    created_user = await database.users.find_one({"_id": result.inserted_id})
    
    # Create access token
    access_token = create_access_token(data={"sub": str(created_user["_id"])})
    
    # Remove password from response
    user_response = User(**created_user).dict()
    user_response["id"] = str(user_response["id"])
    del user_response["password_hash"]
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user_response
    }

@app.post("/auth/login", response_model=Token)
async def login(user: UserLogin):
    # Find user
    db_user = await database.users.find_one({"email": user.email})
    if not db_user or not verify_password(user.password, db_user["password_hash"]):
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    
    # Create access token
    access_token = create_access_token(data={"sub": str(db_user["_id"])})
    
    # Remove password from response
    user_response = User(**db_user).dict()
    user_response["id"] = str(user_response["id"])
    del user_response["password_hash"]
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user_response
    }

# User Routes
@app.get("/users/me")
async def get_current_user_profile(current_user=Depends(get_current_user)):
    user_response = User(**current_user).dict()
    user_response["id"] = str(user_response["id"])
    del user_response["password_hash"]
    return user_response

# Notes Routes
@app.get("/notes")
async def get_notes(page: int = 1, limit: int = 20, current_user=Depends(get_current_user)):
    skip = (page - 1) * limit
    
    # Get notes
    cursor = database.notes.find({"user_id": current_user["_id"]}).sort("created_at", -1)
    notes = await cursor.skip(skip).limit(limit).to_list(limit)
    
    # Get total count
    total = await database.notes.count_documents({"user_id": current_user["_id"]})
    
    # Convert ObjectId to string
    for note in notes:
        note["id"] = str(note["_id"])
        del note["_id"]
        note["user_id"] = str(note["user_id"])
    
    return {
        "notes": notes,
        "total": total,
        "page": page,
        "per_page": limit,
        "total_pages": (total + limit - 1) // limit
    }

@app.post("/notes")
async def create_note(note: NoteCreate, current_user=Depends(get_current_user)):
    new_note = {
        "user_id": current_user["_id"],
        "title": note.title,
        "content": note.content,
        "tags": note.tags,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow()
    }
    
    result = await database.notes.insert_one(new_note)
    created_note = await database.notes.find_one({"_id": result.inserted_id})
    
    # Convert ObjectId to string
    created_note["id"] = str(created_note["_id"])
    del created_note["_id"]
    created_note["user_id"] = str(created_note["user_id"])
    
    return created_note

@app.get("/notes/{note_id}")
async def get_note(note_id: str, current_user=Depends(get_current_user)):
    if not ObjectId.is_valid(note_id):
        raise HTTPException(status_code=400, detail="Invalid note ID")
    
    note = await database.notes.find_one({
        "_id": ObjectId(note_id),
        "user_id": current_user["_id"]
    })
    
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    
    # Convert ObjectId to string
    note["id"] = str(note["_id"])
    del note["_id"]
    note["user_id"] = str(note["user_id"])
    
    return note

@app.put("/notes/{note_id}")
async def update_note(note_id: str, note_update: NoteUpdate, current_user=Depends(get_current_user)):
    if not ObjectId.is_valid(note_id):
        raise HTTPException(status_code=400, detail="Invalid note ID")
    
    # Check if note exists and belongs to user
    existing_note = await database.notes.find_one({
        "_id": ObjectId(note_id),
        "user_id": current_user["_id"]
    })
    
    if not existing_note:
        raise HTTPException(status_code=404, detail="Note not found")
    
    # Update fields
    update_data = {}
    if note_update.title is not None:
        update_data["title"] = note_update.title
    if note_update.content is not None:
        update_data["content"] = note_update.content
    if note_update.tags is not None:
        update_data["tags"] = note_update.tags
    
    update_data["updated_at"] = datetime.utcnow()
    
    await database.notes.update_one(
        {"_id": ObjectId(note_id)},
        {"$set": update_data}
    )
    
    # Return updated note
    updated_note = await database.notes.find_one({"_id": ObjectId(note_id)})
    updated_note["id"] = str(updated_note["_id"])
    del updated_note["_id"]
    updated_note["user_id"] = str(updated_note["user_id"])
    
    return updated_note

@app.delete("/notes/{note_id}")
async def delete_note(note_id: str, current_user=Depends(get_current_user)):
    if not ObjectId.is_valid(note_id):
        raise HTTPException(status_code=400, detail="Invalid note ID")
    
    result = await database.notes.delete_one({
        "_id": ObjectId(note_id),
        "user_id": current_user["_id"]
    })
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Note not found")
    
    return {"message": "Note deleted successfully"}

@app.get("/notes/search")
async def search_notes(q: str = "", tags: str = "", page: int = 1, limit: int = 20, current_user=Depends(get_current_user)):
    skip = (page - 1) * limit
    
    # Build search query
    search_query = {"user_id": current_user["_id"]}
    
    if q:
        search_query["$or"] = [
            {"title": {"$regex": q, "$options": "i"}},
            {"content": {"$regex": q, "$options": "i"}}
        ]
    
    if tags:
        tag_list = [tag.strip() for tag in tags.split(",")]
        search_query["tags"] = {"$in": tag_list}
    
    # Get notes
    cursor = database.notes.find(search_query).sort("created_at", -1)
    notes = await cursor.skip(skip).limit(limit).to_list(limit)
    
    # Get total count
    total = await database.notes.count_documents(search_query)
    
    # Convert ObjectId to string
    for note in notes:
        note["id"] = str(note["_id"])
        del note["_id"]
        note["user_id"] = str(note["user_id"])
    
    return {
        "notes": notes,
        "total": total,
        "page": page,
        "per_page": limit,
        "total_pages": (total + limit - 1) // limit
    }

@app.get("/")
async def root():
    return {"message": "Notes API is running!"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
