use ava_common::AvaError;
use bytes::Bytes;
use reqwest::Client;
use std::path::{Path, PathBuf};
use std::time::Duration;
use uuid::Uuid;

#[derive(Clone)]
pub struct AudioStorage { local_dir: PathBuf, job_store_url: Option<String>, client: Client }

impl AudioStorage {
    pub fn new(local_dir: impl Into<PathBuf>, job_store_url: Option<String>) -> Self {
        Self { local_dir: local_dir.into(), job_store_url, client: Client::builder().timeout(Duration::from_secs(60)).build().expect("c") }
    }
    pub async fn ensure_dir(&self) -> Result<(), AvaError> {
        tokio::fs::create_dir_all(&self.local_dir).await.map_err(|e| AvaError::Storage(e.to_string()))
    }
    pub async fn put(&self, job_id: &Uuid, data: &Bytes) -> Result<String, AvaError> {
        self.ensure_dir().await?;
        let path = self.local_dir.join(format!("{job_id}.mp3"));
        tokio::fs::write(&path, data).await.map_err(|e| AvaError::Storage(e.to_string()))?;
        Ok(path.to_string_lossy().to_string())
    }
    pub async fn get_bytes(&self, key: &str) -> Result<Bytes, AvaError> {
        if Path::new(key).exists() {
            return Ok(Bytes::from(tokio::fs::read(key).await.map_err(|e| AvaError::NotFound(e.to_string()))?));
        }
        let p = self.local_dir.join(key);
        if p.exists() {
            return Ok(Bytes::from(tokio::fs::read(&p).await.map_err(|e| AvaError::Storage(e.to_string()))?));
        }
        Err(AvaError::NotFound("audio not found".into()))
    }
}
