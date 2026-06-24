require('dotenv').config();
const express = require('express');
const multer = require('multer');
const axios = require('axios');
const cors = require('cors');
const { v4: uuidv4 } = require('uuid');

const app = express();
const PORT = process.env.PORT || 5000;
const AI_AGENT_URL = process.env.AI_AGENT_URL || 'http://localhost:8000';

app.use(cors());
app.use(express.json());

const upload = multer({ storage: multer.memoryStorage(), limits: { fileSize: 5 * 1024 * 1024 } });

// Convert image buffer to base64 data URL (with proper prefix)
const bufferToBase64 = (buffer, mimeType) => {
  const base64 = buffer.toString('base64');
  return `data:${mimeType};base64,${base64}`;
};

app.post('/api/transform', upload.single('image'), async (req, res) => {
  try {
    if (!req.file) {
      return res.status(400).json({ error: 'No image file provided' });
    }
    const style = req.body.style;
    if (!style) {
      return res.status(400).json({ error: 'Style is required' });
    }

    // Convert uploaded image to base64 (full data URL)
    const base64Image = bufferToBase64(req.file.buffer, req.file.mimetype);

    // Call FastAPI agent directly with base64
    const agentResponse = await axios.post(`${AI_AGENT_URL}/transform`, {
      image_url: base64Image,   // FastAPI expects a full base64 data URL
      style: style,
    });

    res.json({ jobId: agentResponse.data.job_id, status: agentResponse.data.status });
  } catch (error) {
    console.error('Error:', error.message);
    if (error.response) {
      console.error('Agent response error:', error.response.data);
      return res.status(error.response.status || 500).json({ 
        error: 'AI agent error', 
        details: error.response.data 
      });
    }
    res.status(500).json({ error: 'Transformation failed', details: error.message });
  }
});

app.get('/api/status/:jobId', async (req, res) => {
  try {
    const agentStatus = await axios.get(`${AI_AGENT_URL}/status/${req.params.jobId}`);
    const { status, result_url, error } = agentStatus.data;
    res.json({ jobId: req.params.jobId, status, resultUrl: result_url, error });
  } catch (error) {
    console.error('Status error:', error.message);
    res.status(500).json({ error: 'Failed to fetch status' });
  }
});

app.get('/api/health', (req, res) => {
  res.json({ status: 'ok', aiAgent: AI_AGENT_URL });
});

app.listen(PORT, () => {
  console.log(`Express backend running on http://localhost:${PORT}`);
  console.log(`Using AI Agent at: ${AI_AGENT_URL}`);
});