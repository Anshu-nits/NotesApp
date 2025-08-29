import axios from 'axios';

const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_BASE_URL,
});

// Add auth token to requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Handle auth errors
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token');
      localStorage.removeItem('user');
      window.location.href = '/login';
    }
    return Promise.reject(error);
  }
);

export const authAPI = {
  register: async (email, password, full_name) => {
    const response = await api.post('/auth/register', { email, password, full_name });
    return response.data;
  },

  login: async (email, password) => {
    const response = await api.post('/auth/login', { email, password });
    return response.data;
  },

  getCurrentUser: async () => {
    const response = await api.get('/users/me');
    return response.data;
  },
};

export const notesAPI = {
  getNotes: async (page = 1, limit = 20) => {
    const response = await api.get(`/notes?page=${page}&limit=${limit}`);
    return response.data;
  },

  createNote: async (title, content, tags) => {
    const response = await api.post('/notes', { title, content, tags });
    return response.data;
  },

  updateNote: async (id, title, content, tags) => {
    const response = await api.put(`/notes/${id}`, { title, content, tags });
    return response.data;
  },

  deleteNote: async (id) => {
    await api.delete(`/notes/${id}`);
  },

  searchNotes: async (query, tags = '', page = 1) => {
    const response = await api.get(`/notes/search?q=${query}&tags=${tags}&page=${page}`);
    return response.data;
  },
};