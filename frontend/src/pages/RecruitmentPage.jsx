import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Briefcase,
  Building2,
  CalendarClock,
  CheckCircle2,
  FileText,
  GraduationCap,
  IndianRupee,
  Loader2,
  MapPin,
  RefreshCw,
  Upload,
} from 'lucide-react';
import EmptyState from '../components/EmptyState';
import PageHeader from '../components/PageHeader';
import {
  fetchRecruitmentById,
  fetchRecruitments,
  uploadRecruitmentPdf,
} from '../services/api';

const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024; // 10 MB
const NOT_SPECIFIED = 'Not specified';

function displayValue(value) {
  if (value === null || value === undefined || value === '') {
    return NOT_SPECIFIED;
  }
  return String(value);
}

function formatDate(value) {
  if (!value) return NOT_SPECIFIED;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return NOT_SPECIFIED;
  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

export default function RecruitmentPage() {
  const fileInputRef = useRef(null);

  const [recruitments, setRecruitments] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [selectedDetail, setSelectedDetail] = useState(null);
  const [listLoading, setListLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState(null);
  const [uploadSuccess, setUploadSuccess] = useState(null);

  const loadRecruitments = useCallback(async (signal, preferredId = null) => {
    setListLoading(true);
    try {
      const items = await fetchRecruitments(signal);
      setRecruitments(items);
      if (preferredId) {
        setSelectedId(preferredId);
      } else if (items.length > 0) {
        setSelectedId((prev) => prev ?? items[0].id);
      }
    } catch (err) {
      if (err.name === 'AbortError') return;
      setError(err.message || 'Failed to load recruitment opportunities.');
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadRecruitments(controller.signal);
    return () => controller.abort();
  }, [loadRecruitments]);

  useEffect(() => {
    if (!selectedId) {
      setSelectedDetail(null);
      return;
    }

    const controller = new AbortController();
    setDetailLoading(true);
    fetchRecruitmentById(selectedId, controller.signal)
      .then((detail) => {
        setSelectedDetail(detail);
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setError(err.message || 'Failed to load recruitment details.');
      })
      .finally(() => {
        setDetailLoading(false);
      });

    return () => controller.abort();
  }, [selectedId]);

  const validateAndUpload = async (file) => {
    if (!file) return;

    setError(null);
    setUploadSuccess(null);

    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError('Only PDF files (.pdf) are supported.');
      return;
    }

    if (file.size === 0) {
      setError('The selected PDF file is empty.');
      return;
    }

    if (file.size > MAX_FILE_SIZE_BYTES) {
      setError('File exceeds the 10 MB maximum upload limit.');
      return;
    }

    setUploading(true);
    try {
      const created = await uploadRecruitmentPdf(file);
      setUploadSuccess(
        `Extracted and saved ${created.company_name} — ${created.role} (${created.source_filename || file.name}).`
      );
      await loadRecruitments(undefined, created.id);
    } catch (err) {
      setError(err.message || 'Failed to process recruitment PDF.');
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  const handleFileChange = (event) => {
    const file = event.target.files?.[0];
    validateAndUpload(file);
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files?.[0];
    validateAndUpload(file);
  };

  const handleDragOver = (event) => {
    event.preventDefault();
    if (!isDragging) setIsDragging(true);
  };

  const handleDragLeave = (event) => {
    event.preventDefault();
    setIsDragging(false);
  };

  return (
    <div>
      <PageHeader
        title="Recruitment Opportunities"
        subtitle="Upload campus placement PDFs to extract structured requirements and manage opportunities."
        rightContent={
          <button
            type="button"
            onClick={() => loadRecruitments()}
            disabled={listLoading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${listLoading ? 'animate-spin' : ''}`} />
            Refresh List
          </button>
        }
      />

      {/* PDF Upload Dropzone */}
      <div
        onDrop={handleDrop}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        className={`mb-6 rounded-xl border-2 border-dashed p-6 transition-colors ${
          isDragging
            ? 'border-indigo-500 bg-indigo-50/60'
            : 'border-slate-300 bg-white hover:border-slate-400'
        }`}
      >
        <div className="flex flex-col items-center justify-center text-center">
          <div className="mb-3 rounded-full bg-indigo-50 p-3 text-indigo-600">
            {uploading ? (
              <Loader2 className="h-6 w-6 animate-spin" />
            ) : (
              <Upload className="h-6 w-6" />
            )}
          </div>
          <h2 className="text-sm font-semibold text-slate-900">
            {uploading ? 'Extracting recruitment details...' : 'Upload Recruitment Notification PDF'}
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Drag and drop a PDF file here, or click to browse. Maximum file size: 10 MB.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleFileChange}
            disabled={uploading}
            className="hidden"
            id="recruitment-pdf-upload"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-xs hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <FileText className="h-4 w-4" />
            {uploading ? 'Processing PDF...' : 'Select PDF File'}
          </button>
        </div>
      </div>

      {/* Status Alerts */}
      {error && (
        <div className="mb-6 flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
          <div>
            <p className="font-semibold">Unable to process request</p>
            <p className="mt-0.5 text-rose-700">{error}</p>
          </div>
        </div>
      )}

      {uploadSuccess && (
        <div className="mb-6 flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
          <div>
            <p className="font-semibold">Recruitment PDF processed</p>
            <p className="mt-0.5 text-emerald-700">{uploadSuccess}</p>
          </div>
        </div>
      )}

      {/* Opportunity List & Detail View */}
      {listLoading && recruitments.length === 0 ? (
        <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-12 text-sm text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          Loading recruitment opportunities...
        </div>
      ) : recruitments.length === 0 ? (
        <EmptyState
          icon={Briefcase}
          badgeText="0 Opportunities"
          title="No recruitment opportunities yet"
          description="Upload a campus placement notification PDF above to extract company, role, eligibility, skills, and deadline details."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Saved Opportunities List */}
          <div className="space-y-3 lg:col-span-5">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-500">
              Saved Opportunities ({recruitments.length})
            </h2>
            <div className="space-y-2.5">
              {recruitments.map((item) => {
                const isSelected = item.id === selectedId;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full rounded-xl border p-4 text-left transition-all ${
                      isSelected
                        ? 'border-indigo-500 bg-indigo-50/40 ring-1 ring-indigo-500'
                        : 'border-slate-200 bg-white hover:border-slate-300'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-slate-900">{item.company_name}</p>
                        <p className="mt-0.5 text-sm text-slate-600">{item.role}</p>
                      </div>
                      <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
                        {item.eligible_batch ? `Batch ${item.eligible_batch}` : NOT_SPECIFIED}
                      </span>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3.5 w-3.5" />
                        {displayValue(item.location)}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <GraduationCap className="h-3.5 w-3.5" />
                        CGPA: {item.minimum_cgpa !== null && item.minimum_cgpa !== undefined ? item.minimum_cgpa : NOT_SPECIFIED}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <CalendarClock className="h-3.5 w-3.5" />
                        Due: {formatDate(item.application_deadline)}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Selected Opportunity Detail Panel */}
          <div className="lg:col-span-7">
            <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">
              Extracted Details
            </h2>
            {detailLoading ? (
              <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-16 text-sm text-slate-500">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Loading details...
              </div>
            ) : selectedDetail ? (
              <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
                <div className="border-b border-slate-100 pb-4">
                  <div className="flex items-center gap-2 text-xs font-medium text-indigo-600">
                    <Building2 className="h-4 w-4" />
                    <span>{selectedDetail.company_name}</span>
                  </div>
                  <h3 className="mt-1 text-xl font-semibold text-slate-900">
                    {selectedDetail.role}
                  </h3>
                  <p className="mt-1 text-xs text-slate-500">
                    Source: {displayValue(selectedDetail.source_filename)} · Added{' '}
                    {formatDate(selectedDetail.created_at)}
                  </p>
                </div>

                {/* Key Metadata Grid */}
                <dl className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div className="rounded-lg bg-slate-50 p-3">
                    <dt className="text-xs font-medium text-slate-500">Eligible Batch</dt>
                    <dd className="mt-1 text-sm font-medium text-slate-900">
                      {displayValue(selectedDetail.eligible_batch)}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <dt className="text-xs font-medium text-slate-500">Minimum CGPA</dt>
                    <dd className="mt-1 text-sm font-medium text-slate-900">
                      {selectedDetail.minimum_cgpa !== null &&
                      selectedDetail.minimum_cgpa !== undefined
                        ? selectedDetail.minimum_cgpa
                        : NOT_SPECIFIED}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <dt className="text-xs font-medium text-slate-500">Location</dt>
                    <dd className="mt-1 text-sm font-medium text-slate-900">
                      {displayValue(selectedDetail.location)}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <dt className="flex items-center gap-1 text-xs font-medium text-slate-500">
                      <IndianRupee className="h-3 w-3" />
                      Salary / CTC
                    </dt>
                    <dd className="mt-1 text-sm font-medium text-slate-900">
                      {displayValue(selectedDetail.salary_or_ctc)}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <dt className="text-xs font-medium text-slate-500">Application Deadline</dt>
                    <dd className="mt-1 text-sm font-medium text-slate-900">
                      {formatDate(selectedDetail.application_deadline)}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <dt className="text-xs font-medium text-slate-500">Interview Date</dt>
                    <dd className="mt-1 text-sm font-medium text-slate-900">
                      {formatDate(selectedDetail.interview_date)}
                    </dd>
                  </div>
                </dl>

                {/* Required Skills */}
                <div className="mt-5">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Required Skills
                  </h4>
                  {selectedDetail.required_skills && selectedDetail.required_skills.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {selectedDetail.required_skills.map((skill) => (
                        <span
                          key={skill}
                          className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700"
                        >
                          {skill}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="mt-1.5 text-sm text-slate-500">{NOT_SPECIFIED}</p>
                  )}
                </div>

                {/* Narrative Sections */}
                <div className="mt-5 space-y-4">
                  <div>
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Job Description
                    </h4>
                    <p className="mt-1 whitespace-pre-line text-sm text-slate-700">
                      {displayValue(selectedDetail.job_description)}
                    </p>
                  </div>
                  <div>
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Selection Process
                    </h4>
                    <p className="mt-1 whitespace-pre-line text-sm text-slate-700">
                      {displayValue(selectedDetail.selection_process)}
                    </p>
                  </div>
                  <div>
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Additional Information
                    </h4>
                    <p className="mt-1 whitespace-pre-line text-sm text-slate-700">
                      {displayValue(selectedDetail.additional_information)}
                    </p>
                  </div>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
