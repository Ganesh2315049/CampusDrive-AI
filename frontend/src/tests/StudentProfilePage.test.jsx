import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '../context/AuthContext';
import StudentProfilePage from '../pages/StudentProfilePage';
import * as api from '../services/api';

const UNLINKED_USER = {
  id: 10,
  email: 'priya@example.edu',
  full_name: 'Priya Verma',
  role: 'USER',
  is_active: true,
  student: null,
};

const LINKED_PROFILE = {
  id: 7,
  name: 'Priya Verma',
  email: 'priya@example.edu',
  college: 'NIT Trichy',
  batch: '2026',
  cgpa: 8.8,
  skills: 'Python, SQL',
  timezone: 'Asia/Kolkata',
};

const LINKED_USER = {
  ...UNLINKED_USER,
  student: LINKED_PROFILE,
};

const ADMIN_USER = {
  id: 1,
  email: '2315049@nec.edu.in',
  full_name: 'Placement Admin',
  role: 'ADMIN',
  is_active: true,
  student: null,
};

function renderWithAuth(user, refreshUser = vi.fn().mockResolvedValue(user)) {
  return render(
    <MemoryRouter>
      <AuthContext.Provider
        value={{
          user,
          loading: false,
          isAuthenticated: Boolean(user),
          loginWithGoogle: vi.fn(),
          logout: vi.fn(),
          refreshUser,
        }}
      >
        <StudentProfilePage />
      </AuthContext.Provider>
    </MemoryRouter>
  );
}

describe('StudentProfilePage (Milestone 7 Self-Service)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('shows creation form pre-filled with user name and email when profile returns 404', async () => {
    vi.spyOn(api, 'fetchMyStudentProfile').mockRejectedValue(
      Object.assign(new Error('Not found'), { status: 404 })
    );

    renderWithAuth(UNLINKED_USER);

    expect(
      await screen.findByText(/Welcome, Priya Verma! Complete your student profile/i)
    ).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    expect(screen.getByLabelText('Full Name')).toHaveValue('Priya Verma');
    expect(screen.getByLabelText('Email Address')).toHaveValue('priya@example.edu');
    expect(screen.queryByLabelText(/user_id/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Create Profile' })).toBeInTheDocument();
  });

  it('creates profile via createMyStudentProfile and calls auth.refreshUser()', async () => {
    const user = userEvent.setup();
    const refreshUser = vi.fn().mockResolvedValue(LINKED_USER);
    vi.spyOn(api, 'fetchMyStudentProfile').mockRejectedValue(
      Object.assign(new Error('Not found'), { status: 404 })
    );
    const createSpy = vi
      .spyOn(api, 'createMyStudentProfile')
      .mockResolvedValue(LINKED_PROFILE);

    renderWithAuth(UNLINKED_USER, refreshUser);

    await screen.findByRole('button', { name: 'Create Profile' });
    await user.type(screen.getByLabelText('College'), 'NIT Trichy');
    await user.type(screen.getByLabelText('Batch'), '2026');
    await user.type(screen.getByLabelText('CGPA (0–10)'), '8.8');
    await user.type(screen.getByLabelText('Skills (comma-separated)'), 'Python, SQL');
    await user.selectOptions(screen.getByLabelText('Preferred IANA Timezone'), 'Asia/Kolkata');

    await user.click(screen.getByRole('button', { name: 'Create Profile' }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith({
        name: 'Priya Verma',
        email: 'priya@example.edu',
        college: 'NIT Trichy',
        batch: '2026',
        cgpa: 8.8,
        skills: 'Python, SQL',
        timezone: 'Asia/Kolkata',
      });
      expect(refreshUser).toHaveBeenCalledTimes(1);
    });

    expect(
      await screen.findByText(/Your student profile is now created and linked to your account\./i)
    ).toBeInTheDocument();
    expect(screen.getByText('Profile Linked')).toBeInTheDocument();
  });

  it('displays linked USER profile and updates via updateMyStudentProfile + refreshUser()', async () => {
    const user = userEvent.setup();
    const refreshUser = vi.fn().mockResolvedValue(LINKED_USER);
    vi.spyOn(api, 'fetchMyStudentProfile').mockResolvedValue(LINKED_PROFILE);
    const updatedProfile = { ...LINKED_PROFILE, cgpa: 9.2, skills: 'Python, FastAPI' };
    const updateSpy = vi
      .spyOn(api, 'updateMyStudentProfile')
      .mockResolvedValue(updatedProfile);

    renderWithAuth(LINKED_USER, refreshUser);

    expect(await screen.findByText('Profile Linked')).toBeInTheDocument();
    expect(screen.getByText('NIT Trichy')).toBeInTheDocument();
    expect(screen.getByText('8.8')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Edit Profile/i }));
    const cgpaInput = screen.getByLabelText('CGPA (0–10)');
    await user.clear(cgpaInput);
    await user.type(cgpaInput, '9.2');

    const skillsInput = screen.getByLabelText('Skills (comma-separated)');
    await user.clear(skillsInput);
    await user.type(skillsInput, 'Python, FastAPI');

    await user.click(screen.getByRole('button', { name: 'Save Changes' }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith({
        name: 'Priya Verma',
        email: 'priya@example.edu',
        college: 'NIT Trichy',
        batch: '2026',
        cgpa: 9.2,
        skills: 'Python, FastAPI',
        timezone: 'Asia/Kolkata',
      });
      expect(refreshUser).toHaveBeenCalledTimes(1);
    });

    expect(await screen.findByText('Your student profile has been updated.')).toBeInTheDocument();
    expect(screen.getByText('9.2')).toBeInTheDocument();
  });

  it('restricts ADMIN from viewing or editing private student profiles', async () => {
    const fetchSpy = vi.spyOn(api, 'fetchMyStudentProfile');

    renderWithAuth(ADMIN_USER);

    expect(
      await screen.findByText('Admin Access Restricted for Private Student Profiles')
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to Admin Dashboard' })).toHaveAttribute(
      'href',
      '/admin'
    );
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Create Profile' })).not.toBeInTheDocument();
  });

  it('handles validation errors and API conflict/server errors cleanly', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'fetchMyStudentProfile').mockRejectedValue(
      Object.assign(new Error('Not found'), { status: 404 })
    );
    vi.spyOn(api, 'createMyStudentProfile').mockRejectedValue(
      Object.assign(new Error("A student with email 'priya@example.edu' already exists."), {
        status: 409,
      })
    );

    renderWithAuth(UNLINKED_USER);
    await screen.findByRole('button', { name: 'Create Profile' });

    await user.type(screen.getByLabelText('College'), 'NIT');
    await user.type(screen.getByLabelText('Batch'), '2026');
    await user.type(screen.getByLabelText('CGPA (0–10)'), '8.5');
    await user.click(screen.getByRole('button', { name: 'Create Profile' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      "A student with email 'priya@example.edu' already exists."
    );
  });
});
