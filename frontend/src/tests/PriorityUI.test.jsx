import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PriorityBadge from '../components/PriorityBadge';
import TopRecommendationCard from '../components/TopRecommendationCard';
import DashboardPage from '../pages/DashboardPage';
import RecruitmentPage from '../pages/RecruitmentPage';
import * as api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual('../services/api');
  return {
    ...actual,
    fetchDashboardSummary: vi.fn(),
    fetchStudents: vi.fn(),
    fetchCalendarStatus: vi.fn(),
    fetchCalendarProposals: vi.fn(),
    fetchPriorityRecommendations: vi.fn(),
    fetchRecruitments: vi.fn(),
    fetchRecruitmentById: vi.fn(),
  };
});

const STUDENT_ONE = {
  id: 1,
  name: 'Aarav Sharma',
  email: 'aarav@example.edu',
  college: 'NIT',
  batch: '2026',
  cgpa: 8.5,
  skills: 'Python, SQL',
  timezone: 'Asia/Kolkata',
};

const STUDENT_TWO = {
  id: 2,
  name: 'Diya Patel',
  email: 'diya@example.edu',
  college: 'NIT',
  batch: '2026',
  cgpa: 7.2,
  skills: 'Java',
  timezone: 'Asia/Kolkata',
};

const DASHBOARD_SUMMARY = {
  total_opportunities: 4,
  eligible_opportunities: 2,
  upcoming_deadlines_count: 3,
  pending_preparation_tasks: 5,
  upcoming_deadlines: [],
  recent_executions: [],
};

const TOP_RECOMMENDATION = {
  recruitment_id: 101,
  company_name: 'Acme Tech',
  role: 'Software Engineer',
  priority_score: 88,
  priority_category: 'High',
  eligibility_status: 'eligible',
  application_deadline: '2026-12-20T00:00:00Z',
  days_until_deadline: 5,
  total_tasks: 4,
  completed_tasks: 2,
  remaining_tasks: 2,
  completion_percentage: 50,
  reasons: ['You are eligible for this drive.', 'Deadline is in 5 days.'],
  missing_info: ['Interview date is not specified yet.'],
  recommended_action: 'Complete the remaining 2 preparation tasks and submit your application.',
};

const RECRUITMENTS_LIST = [
  {
    id: 101,
    company_name: 'Acme Tech',
    role: 'Software Engineer',
    eligible_batch: '2026',
    minimum_cgpa: 7.5,
    location: 'Bengaluru',
    application_deadline: '2026-12-20T00:00:00Z',
  },
  {
    id: 102,
    company_name: 'Beta Cloud',
    role: 'Backend Intern',
    eligible_batch: '2026',
    minimum_cgpa: 7.0,
    location: 'Hyderabad',
    application_deadline: '2026-12-25T00:00:00Z',
  },
  {
    id: 103,
    company_name: 'Gamma Systems',
    role: 'Data Analyst',
    eligible_batch: '2026',
    minimum_cgpa: 9.0,
    location: 'Pune',
    application_deadline: '2026-12-28T00:00:00Z',
  },
  {
    id: 104,
    company_name: 'Delta Corp',
    role: 'QA Engineer',
    eligible_batch: '2026',
    minimum_cgpa: 6.5,
    location: 'Remote',
    application_deadline: '2026-12-01T00:00:00Z',
  },
];

const RECRUITMENT_DETAIL_101 = {
  ...RECRUITMENTS_LIST[0],
  source_filename: 'acme_swe.pdf',
  created_at: '2026-12-01T10:00:00Z',
  salary_or_ctc: '18 LPA',
  interview_date: null,
  required_skills: ['Python', 'SQL'],
  job_description: 'Build scalable backend services.',
  selection_process: 'Online test followed by 2 technical interviews.',
  additional_information: 'Open to 2026 batch.',
};

function renderDashboard(healthState = { loading: false, connected: true, error: null }) {
  return render(
    <MemoryRouter>
      <DashboardPage healthState={healthState} />
    </MemoryRouter>
  );
}

function renderRecruitmentPage() {
  return render(
    <MemoryRouter>
      <RecruitmentPage />
    </MemoryRouter>
  );
}

describe('PriorityBadge', () => {
  it('renders High category correctly', () => {
    render(<PriorityBadge category="High" />);
    expect(screen.getByText('High')).toBeInTheDocument();
  });

  it('renders Medium and Low categories correctly', () => {
    const { rerender } = render(<PriorityBadge category="Medium" />);
    expect(screen.getByText('Medium')).toBeInTheDocument();

    rerender(<PriorityBadge category="Low" />);
    expect(screen.getByText('Low')).toBeInTheDocument();
  });

  it('renders Needs Evaluation category correctly', () => {
    render(<PriorityBadge category="Needs Evaluation" />);
    expect(screen.getByText('Needs Evaluation')).toBeInTheDocument();
  });

  it('renders Ineligible and Expired categories correctly', () => {
    const { rerender } = render(<PriorityBadge category="Ineligible" />);
    expect(screen.getByText('Ineligible')).toBeInTheDocument();

    rerender(<PriorityBadge category="Expired" />);
    expect(screen.getByText('Expired')).toBeInTheDocument();
  });

  it('uses neutral fallback for unknown or missing category', () => {
    const { rerender } = render(<PriorityBadge category="CustomTier" />);
    expect(screen.getByText('CustomTier')).toBeInTheDocument();

    rerender(<PriorityBadge />);
    expect(screen.getByText('Unknown')).toBeInTheDocument();
  });
});

describe('TopRecommendationCard', () => {
  it('displays company, role, score, category, deadline, progress, reasons, missing info, and recommended action', () => {
    render(<TopRecommendationCard recommendation={TOP_RECOMMENDATION} />);

    expect(screen.getByText('Acme Tech — Software Engineer')).toBeInTheDocument();
    expect(screen.getByText('88 / 100')).toBeInTheDocument();
    expect(screen.getByText('High')).toBeInTheDocument();
    expect(screen.getByText(/5 day\(s\) left/i)).toBeInTheDocument();
    expect(screen.getByText('2 / 4 completed (2 remaining · 50%)')).toBeInTheDocument();
    expect(screen.getByText('You are eligible for this drive.')).toBeInTheDocument();
    expect(screen.getByText('Deadline is in 5 days.')).toBeInTheDocument();
    expect(screen.getByText('Missing Information')).toBeInTheDocument();
    expect(screen.getByText('Interview date is not specified yet.')).toBeInTheDocument();
    expect(
      screen.getByText(/Complete the remaining 2 preparation tasks and submit your application\./i)
    ).toBeInTheDocument();
  });

  it('handles optional or missing fields safely', () => {
    const { container, rerender } = render(<TopRecommendationCard recommendation={null} />);
    expect(container).toBeEmptyDOMElement();

    rerender(
      <TopRecommendationCard
        recommendation={{
          company_name: 'Minimal Corp',
          role: 'Analyst',
          priority_score: 45,
          priority_category: 'Needs Evaluation',
        }}
      />
    );

    expect(screen.getByText('Minimal Corp — Analyst')).toBeInTheDocument();
    expect(screen.getByText('45 / 100')).toBeInTheDocument();
    expect(screen.getByText('Needs Evaluation')).toBeInTheDocument();
    expect(screen.getByText('Deadline not specified')).toBeInTheDocument();
    expect(screen.getByText('No tasks created yet')).toBeInTheDocument();
    expect(screen.queryByText('Why Prioritized')).not.toBeInTheDocument();
    expect(screen.queryByText('Missing Information')).not.toBeInTheDocument();
    expect(screen.queryByText(/Next Action:/i)).not.toBeInTheDocument();
  });
});

describe('DashboardPage Priority UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.fetchDashboardSummary.mockResolvedValue(DASHBOARD_SUMMARY);
    api.fetchCalendarStatus.mockResolvedValue({
      student_id: 1,
      configured: true,
      connected: false,
    });
    api.fetchCalendarProposals.mockResolvedValue([]);
  });

  it('displays a valid top recommendation', async () => {
    api.fetchStudents.mockResolvedValue([STUDENT_ONE]);
    api.fetchPriorityRecommendations.mockResolvedValue({
      student_id: 1,
      top_recommendation: TOP_RECOMMENDATION,
      items: [TOP_RECOMMENDATION],
    });

    renderDashboard();

    expect(await screen.findByText('Acme Tech — Software Engineer')).toBeInTheDocument();
    expect(screen.getByText('88 / 100')).toBeInTheDocument();
    expect(screen.getByText('High')).toBeInTheDocument();
  });

  it('displays a meaningful empty state when top_recommendation is null', async () => {
    api.fetchStudents.mockResolvedValue([STUDENT_ONE]);
    api.fetchPriorityRecommendations.mockResolvedValue({
      student_id: 1,
      top_recommendation: null,
      items: [
        {
          recruitment_id: 102,
          company_name: 'Beta Cloud',
          role: 'Backend Intern',
          priority_score: 40,
          priority_category: 'Needs Evaluation',
        },
      ],
    });

    renderDashboard();

    expect(await screen.findByText('No actionable recommendation yet')).toBeInTheDocument();
    expect(
      screen.getByText(/Run Eligibility Analysis on Agent Activity/i)
    ).toBeInTheDocument();
  });

  it('handles no-student state without calling the priority API', async () => {
    api.fetchStudents.mockResolvedValue([]);

    renderDashboard();

    expect(await screen.findByText('No student profile configured')).toBeInTheDocument();
    expect(api.fetchPriorityRecommendations).not.toHaveBeenCalled();
  });

  it('handles priority API errors without breaking dashboard KPI sections', async () => {
    api.fetchStudents.mockResolvedValue([STUDENT_ONE]);
    api.fetchPriorityRecommendations.mockRejectedValue(
      new Error('Priority scoring service unavailable')
    );

    renderDashboard();

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Priority scoring service unavailable'
    );
    expect(screen.getByText('Total Opportunities')).toBeInTheDocument();
    expect(screen.getByText('4')).toBeInTheDocument();
    expect(screen.getByText('Eligible Opportunities')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
    expect(screen.getAllByText('Upcoming Deadlines').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Open application deadlines')).toBeInTheDocument();
    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.getByText('Pending Preparation Tasks')).toBeInTheDocument();
    expect(screen.getByText('5')).toBeInTheDocument();
  });
});

describe('RecruitmentPage Priority UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.fetchRecruitments.mockResolvedValue(RECRUITMENTS_LIST);
    api.fetchRecruitmentById.mockResolvedValue(RECRUITMENT_DETAIL_101);
    api.fetchStudents.mockResolvedValue([STUDENT_ONE]);
  });

  it('displays priority badges and scores for opportunities including Needs Evaluation, Ineligible, and Expired distinctly', async () => {
    api.fetchPriorityRecommendations.mockResolvedValue({
      student_id: 1,
      top_recommendation: TOP_RECOMMENDATION,
      items: [
        TOP_RECOMMENDATION,
        {
          recruitment_id: 102,
          company_name: 'Beta Cloud',
          role: 'Backend Intern',
          priority_score: 52,
          priority_category: 'Needs Evaluation',
          eligibility_status: 'unknown',
          application_deadline: '2026-12-25T00:00:00Z',
          days_until_deadline: 10,
          total_tasks: 0,
          completed_tasks: 0,
          remaining_tasks: 0,
          completion_percentage: 0,
          reasons: ['Eligibility has not been evaluated yet.'],
          missing_info: [],
          recommended_action: 'Run Eligibility Analysis.',
        },
        {
          recruitment_id: 103,
          company_name: 'Gamma Systems',
          role: 'Data Analyst',
          priority_score: 10,
          priority_category: 'Ineligible',
          eligibility_status: 'ineligible',
          application_deadline: '2026-12-28T00:00:00Z',
          days_until_deadline: 13,
          total_tasks: 0,
          completed_tasks: 0,
          remaining_tasks: 0,
          completion_percentage: 0,
          reasons: ['CGPA below minimum requirement.'],
          missing_info: [],
          recommended_action: 'Focus on eligible drives.',
        },
        {
          recruitment_id: 104,
          company_name: 'Delta Corp',
          role: 'QA Engineer',
          priority_score: 0,
          priority_category: 'Expired',
          eligibility_status: 'eligible',
          application_deadline: '2026-12-01T00:00:00Z',
          days_until_deadline: -10,
          total_tasks: 0,
          completed_tasks: 0,
          remaining_tasks: 0,
          completion_percentage: 0,
          reasons: ['Application deadline has passed.'],
          missing_info: [],
          recommended_action: 'Archive or skip this expired drive.',
        },
      ],
    });

    renderRecruitmentPage();

    expect(await screen.findByText('88/100')).toBeInTheDocument();
    expect(screen.getByText('52/100')).toBeInTheDocument();
    expect(screen.getByText('10/100')).toBeInTheDocument();
    expect(screen.getByText('0/100')).toBeInTheDocument();

    expect(screen.getAllByText('High').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Needs Evaluation')).toBeInTheDocument();
    expect(screen.getByText('Ineligible')).toBeInTheDocument();
    expect(screen.getByText('Expired')).toBeInTheDocument();
  });

  it('shows "Not evaluated yet" for unknown eligibility and displays preparation progress, reasons, and recommended action', async () => {
    api.fetchRecruitments.mockResolvedValue([RECRUITMENTS_LIST[1]]);
    api.fetchRecruitmentById.mockResolvedValue({
      ...RECRUITMENTS_LIST[1],
      source_filename: 'beta.pdf',
      created_at: '2026-12-02T10:00:00Z',
      required_skills: ['Python'],
    });
    api.fetchPriorityRecommendations.mockResolvedValue({
      student_id: 1,
      top_recommendation: null,
      items: [
        {
          recruitment_id: 102,
          company_name: 'Beta Cloud',
          role: 'Backend Intern',
          priority_score: 55,
          priority_category: 'Needs Evaluation',
          eligibility_status: 'unknown',
          application_deadline: '2026-12-25T00:00:00Z',
          days_until_deadline: 10,
          total_tasks: 4,
          completed_tasks: 1,
          remaining_tasks: 3,
          completion_percentage: 25,
          reasons: ['Eligibility has not been evaluated yet.', '3 preparation tasks remaining.'],
          missing_info: [],
          recommended_action: 'Run Eligibility Analysis on Agent Activity.',
        },
      ],
    });

    renderRecruitmentPage();

    expect(await screen.findByText('Not evaluated yet')).toBeInTheDocument();
    expect(screen.getByText('1/4 done (3 left · 25%)')).toBeInTheDocument();
    expect(screen.getByText('Eligibility has not been evaluated yet.')).toBeInTheDocument();
    expect(screen.getByText('3 preparation tasks remaining.')).toBeInTheDocument();
    expect(screen.getByText('Run Eligibility Analysis on Agent Activity.')).toBeInTheDocument();
  });

  it('handles empty opportunities safely', async () => {
    api.fetchRecruitments.mockResolvedValue([]);
    api.fetchPriorityRecommendations.mockResolvedValue({
      student_id: 1,
      top_recommendation: null,
      items: [],
    });

    renderRecruitmentPage();

    expect(await screen.findByText('No recruitment opportunities yet')).toBeInTheDocument();
  });

  it('handles priority API errors without breaking existing recruitment functionality', async () => {
    api.fetchPriorityRecommendations.mockRejectedValue(
      new Error('Failed to load priority scores')
    );

    renderRecruitmentPage();

    expect(await screen.findByText('Failed to load priority scores')).toBeInTheDocument();
    expect(screen.getByText('Saved Opportunities (4)')).toBeInTheDocument();
    expect(screen.getByText('Extracted Details')).toBeInTheDocument();
    expect(await screen.findByText('Build scalable backend services.')).toBeInTheDocument();
  });

  it('changes the requested student ID when multiple students exist and another student is selected', async () => {
    const user = userEvent.setup();
    api.fetchStudents.mockResolvedValue([STUDENT_ONE, STUDENT_TWO]);
    api.fetchPriorityRecommendations
      .mockResolvedValueOnce({
        student_id: 1,
        top_recommendation: TOP_RECOMMENDATION,
        items: [TOP_RECOMMENDATION],
      })
      .mockResolvedValueOnce({
        student_id: 2,
        top_recommendation: null,
        items: [
          {
            ...TOP_RECOMMENDATION,
            priority_score: 20,
            priority_category: 'Ineligible',
            eligibility_status: 'ineligible',
          },
        ],
      });

    renderRecruitmentPage();

    const select = await screen.findByLabelText('Select student for priority');
    expect(select).toHaveValue('1');
    expect(await screen.findByText('88/100')).toBeInTheDocument();

    await user.selectOptions(select, '2');

    await waitFor(() => {
      expect(api.fetchPriorityRecommendations).toHaveBeenCalledWith('2', undefined);
    });
    expect(await screen.findByText('20/100')).toBeInTheDocument();
    const listButton = screen.getByRole('button', { name: /Acme Tech/i });
    expect(within(listButton).getByText('Ineligible')).toBeInTheDocument();
  });
});
